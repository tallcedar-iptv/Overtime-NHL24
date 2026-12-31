"""Suite engine tests: gates, processes, disk, snapshots/journal, undo/restore, write_transaction, path safety."""
import hashlib
import json
import os
import pathlib
import stat
import struct

import pytest

import fake_gen4b
from overtime_roster.app import durable, paths, procs, suite_common, suite_engine, suite_gen4b
from overtime_roster.app.suite_common import Cancelled, RestoreConflict, SuiteError, PENDING_MARK, RESTORED_MARK
from overtime_roster.app.suite_gen4b import TocFile

G1 = '11111111-2222-3333-4444-555555555555'
G2 = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
SUFFIX = 'Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc'
DATA_TOC_REL = 'game\\Data\\' + SUFFIX
PATCH_TOC_REL = 'game-UPDATE\\Patch\\' + SUFFIX
DATA_CAS_REL = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\cas_00.cas'
PATCH_CAS_REL = 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\cas_00.cas'
MSG_MODS_INSTALLED = 'A mod package is installed by the Mods tab. Revert it on the Mods tab first. Nothing was changed.'


def _ok_facts(root):
    return {'root': str(root), 'shape_ok': True, 'title': 'CUSA37933', 'region': 'us',
            'version': '01.00', 'update': '01.60', 'product_code': 'CUSA37933',
            'game_region': 'us', 'has_update': True, 'patch_layer': True}


def _tx_kw():
    return dict(facts_fn=_ok_facts, processes=lambda: [], program_path=lambda pid: '')


def _chunk_root(tmp_path, name='root', raw=b'hello', guid=G1, stored_raw=None, update=True, patch_layer=True):
    stored = stored_raw if stored_raw is not None else fake_gen4b.stored_blocks(raw)
    toc = fake_gen4b.toc_bytes(chunks=[
        {'guid': guid, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': len(stored)}])
    root = fake_gen4b.build_root(tmp_path / name, update=update, patch_layer=patch_layer,
                                 data_toc=toc, data_cas=stored)
    data_dir = root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01'
    patch_dir = root / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01'
    return {
        'root': root, 'guid': guid,
        'toc_path': data_dir / 'layout.toc', 'cas_path': data_dir / 'cas_00.cas',
        'patch_toc_path': patch_dir / 'layout.toc', 'patch_cas_path': patch_dir / 'cas_00.cas',
        'toc_rel': DATA_TOC_REL, 'cas_rel': DATA_CAS_REL, 'patch_toc_rel': PATCH_TOC_REL,
    }


def _apply(info, new_raw, backups_dir, **kw):
    root = info['root']
    index = suite_gen4b.build_index(root)
    args = _tx_kw()
    args.update(kw)
    return suite_gen4b.replace_chunks(root, index, [(info['guid'], new_raw)],
                                      backups_dir=str(backups_dir), oodle=None, **args)


def _backups(tmp_path):
    return tmp_path / 'backups' / 'suite'


def _undo_file(root, backups_dir):
    key = hashlib.sha1(os.path.normcase(os.path.abspath(str(root))).encode('utf-8')).hexdigest()[:12]
    return pathlib.Path(backups_dir) / f'undo-{key}.json'


def _write_undo_raw(root, backups_dir, entries):
    os.makedirs(backups_dir, exist_ok=True)
    path = _undo_file(root, backups_dir)
    path.write_bytes(json.dumps({'schema': 1, 'root': str(root), 'entries': entries}).encode('utf-8'))
    return path


def _entry(root, backups_dir, snap, toc_after, toc_written, cas_after):
    return {
        'dir': snap['dir'], 'when': snap['when'], 'kind': 'textures', 'note': snap['note'],
        'toc_after': toc_after, 'toc_written': toc_written, 'cas_after': cas_after,
    }


# --- gate matrix ------------------------------------------------------------------------------------------------------
def test_gate_matrix(tmp_path, monkeypatch):
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: '')

    def facts_of(root, **kw):
        return suite_engine.game_facts(root, **kw)

    # US 01.00 base only (no update, no Patch) -> row 3
    r = fake_gen4b.build_root(tmp_path / 'base', update=False, patch_layer=False)
    f = facts_of(r)
    g = suite_engine.write_gate_fast(r, f)
    assert not g['ok'] and g['code'] == 'base-only'
    assert g['message'] == ('Your game is the US 01.00 base only (no game-UPDATE\\Patch). Changing game files '
                            'needs the US 1.60 update. Nothing was changed.')

    # US 01.00 + 01.60 -> passes fast and full
    r = fake_gen4b.build_root(tmp_path / 'ok', update=True, patch_layer=True)
    f = facts_of(r)
    assert f['shape_ok'] and f['has_update'] and f['patch_layer']
    assert suite_engine.write_gate_fast(r, f)['ok'] is True
    assert suite_engine.write_gate(r, f)['ok'] is True

    # row 5 provisional: game-UPDATE present without update param.sfo passes
    r = fake_gen4b.build_root(tmp_path / 'prov', update=True, patch_layer=True, update_param=False)
    f = facts_of(r)
    assert f['has_update'] and f['update'] == '' and f['patch_layer']
    assert suite_engine.write_gate_fast(r, f)['ok'] is True

    # wrong update
    r = fake_gen4b.build_root(tmp_path / 'other', update=True, patch_layer=True, update_version='01.61')
    f = facts_of(r)
    g = suite_engine.write_gate_fast(r, f)
    assert not g['ok'] and g['code'] == 'wrong-update'
    assert g['message'] == ('Your game has the US 01.00 base with update 01.61; changing game files needs the US '
                            '1.60 update. Nothing was changed.')

    # no Patch layer
    r = fake_gen4b.build_root(tmp_path / 'nopatch', update=True, patch_layer=False)
    f = facts_of(r)
    g = suite_engine.write_gate_fast(r, f)
    assert not g['ok'] and g['code'] == 'no-patch'
    assert g['message'] == ('Your game has no Patch layer (game-UPDATE\\Patch). Changing game files needs the US '
                            '1.60 update. Nothing was changed.')

    # row 6a: base game\Patch only (patch_layer True, has_update False)
    r = fake_gen4b.build_root(tmp_path / 'row6a', update=False, patch_layer=False, base_patch=True)
    f = facts_of(r)
    assert f['patch_layer'] is True and f['has_update'] is False
    g = suite_engine.write_gate_fast(r, f)
    assert not g['ok'] and g['code'] == 'base-patch-only'
    assert g['message'] == ('Your game has a game\\Patch folder but no game-UPDATE folder (the US 1.60 update). '
                            'Changing game files needs the US 1.60 update. Nothing was changed.')

    # US base version wrong (01.60 base)
    r = fake_gen4b.build_root(tmp_path / 'base160', update=True, patch_layer=True, version='01.60')
    f = facts_of(r)
    g = suite_engine.write_gate_fast(r, f)
    assert not g['ok'] and g['code'] == 'wrong-base'
    assert g['message'] == ('Your game is the US 01.60 build; changing game files needs the US 01.00 base with the '
                            'US 1.60 update. Nothing was changed.')

    # EU read-only: reads allowed (facts ok), writes refused
    r = fake_gen4b.build_root(tmp_path / 'eu', update=True, patch_layer=True, eu=True)
    f = facts_of(r)
    assert f['shape_ok']
    g = suite_engine.write_gate_fast(r, f)
    assert not g['ok'] and g['code'] == 'eu'
    assert g['message'] == ('Your game is the EU build (CUSA37934). Overtime was built for the US game (CUSA37933) '
                            'and will not change it. Nothing was changed.')

    # bad shape / no root
    bad = tmp_path / 'bad'
    bad.mkdir()
    f = facts_of(bad)
    assert f['shape_ok'] is False
    g = suite_engine.write_gate_fast(bad, f)
    assert g['code'] == 'shape' and g['message'] == 'This folder is not an NHL24PC game folder (no game\\eboot.bin).'
    g0 = suite_engine.write_gate_fast('', facts_of(''))
    assert g0['code'] == 'no_root'
    assert g0['message'] == 'No game folder was found. Set the game in Settings first.'

    # unknown title
    r = fake_gen4b.build_root(tmp_path / 'unk', update=True, patch_layer=True)
    f = facts_of(r)
    f['title'] = ''
    g = suite_engine.write_gate_fast(r, f)
    assert g['code'] == 'unknown-version'
    assert g['message'] == 'Your game version could not be read, so nothing was changed.'

    # <root>-mods directory
    r = fake_gen4b.build_root(tmp_path / 'modsdir', update=True, patch_layer=True, mods=True)
    g = suite_engine.write_gate_fast(r, facts_of(r))
    assert g['code'] == 'mods_dir' and g['message'] == f'{r}-mods exists; shadPS4 would load it over the game. Remove it first.'

    # Centre Ice backup state presence
    r = fake_gen4b.build_root(tmp_path / 'cibackup', update=True, patch_layer=True)
    p = r / 'user' / 'cims_mod_backup'
    p.mkdir(parents=True)
    (p / 'state.json').write_text('{}', encoding='utf-8')
    g = suite_engine.write_gate_fast(r, facts_of(r))
    assert g['code'] == 'centre_ice_backup'
    assert g['message'] == ("Centre Ice's own installer has a backup in this game folder. Overtime will not change "
                            "it; use Centre Ice's Uninstall first or leave it alone.")


def test_m6_parent_mods_installed_state_and_64_cap(tmp_path, monkeypatch):
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app'))
    mods_dir = tmp_path / 'app' / 'backups' / 'mods'
    mods_dir.mkdir(parents=True)

    def write_state(name, obj):
        folder = mods_dir / name
        folder.mkdir(parents=True)
        path = folder / 'state.json'
        if isinstance(obj, str):
            path.write_text(obj, encoding='utf-8')
        else:
            path.write_text(json.dumps(obj), encoding='utf-8')
        return folder

    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: '')
    for status in ('installed', 'installing'):
        folder = write_state('20261223-000001', {'schema': 1, 'root': str(root), 'status': status})
        # Suite writes are no longer refused while the Mods tab has a package installed.
        g = suite_engine.write_gate_fast(root, _ok_facts(root))
        assert g['ok'] is True
        assert suite_engine.mods_installed_problem(root) == MSG_MODS_INSTALLED
        assert suite_engine.mods_installed_state(root) == status
        facts = suite_engine.game_facts(root)
        assert facts['mods_installed'] is True and facts['mods_state'] == status
        assert facts['mods_note'] == suite_engine.MSG_MODS_LAYERED
        assert facts['writable'] is True and facts['write_problem'] == ''
        import shutil
        shutil.rmtree(folder)
    assert suite_engine.mods_installed_state(root) == ''
    assert suite_engine.game_facts(root)['mods_installed'] is False

    # foreign root, corrupt JSON and non-dict states are ignored (never raise)
    write_state('20261223-000002', {'schema': 1, 'root': str(tmp_path / 'other'), 'status': 'installed'})
    write_state('20261223-000003', 'not json at all')
    write_state('20261223-000004', [1, 2, 3])
    assert suite_engine.write_gate_fast(root, _ok_facts(root))['ok'] is True

    # more than 64 state files: only the newest 64 parsed; an old blocking folder is ignored
    old = write_state('19990101-000001', {'root': str(root), 'status': 'installed'})
    old_time = 1000000000
    os.utime(old, (old_time, old_time))
    for i in range(64):
        write_state(f'20261224-{i:06d}', {'root': str(tmp_path / 'other'), 'status': 'installed'})
    assert suite_engine.mods_installed_problem(root) == ''

    # exactly among the newest 64 blocks
    newest = write_state('29990101-000000', {'root': str(root), 'status': 'installed'})
    os.utime(newest, (old_time + 999999999, old_time + 999999999))
    assert suite_engine.mods_installed_problem(root) == MSG_MODS_INSTALLED

    # state.json larger than 1 MiB is ignored (m10)
    import shutil as _shutil
    _shutil.rmtree(newest)
    big = write_state('39990101-000000', {'root': str(root), 'status': 'installed', 'pad': 'A' * (1024 * 1024 + 10)})
    os.utime(big, (old_time + 9999999999, old_time + 9999999999))
    assert suite_engine.mods_installed_problem(root) == ''


def test_fast_vs_full_gate_and_rows_12_13(tmp_path, monkeypatch):
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    facts = _ok_facts(root)
    toc = root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01' / 'layout.toc'
    cas = root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01' / 'cas_00.cas'
    assert suite_engine.write_gate_fast(root, facts)['ok'] is True
    assert suite_engine.write_gate(root, facts)['ok'] is True

    # No TOC/CAS: fast passes, full refuses (root with only a Data layer)
    base = fake_gen4b.build_root(tmp_path / 'base_nocas', update=True, patch_layer=False)
    bcas = base / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01' / 'cas_00.cas'
    assert suite_engine.write_gate_fast(base, _ok_facts(base))['ok'] is True
    bcas.unlink()
    g = suite_engine.write_gate(base, _ok_facts(base))
    assert not g['ok'] and g['code'] == 'no_toc_cas'
    assert g['message'] == 'No TOC or CAS files found.'

    # Read-only file
    os.chmod(cas, stat.S_IREAD)
    try:
        g = suite_engine.write_gate(root, facts)
        if not g['ok']:
            assert g['code'] == 'read_only'
            assert g['message'] == f'Read-only file: {cas}'
    finally:
        os.chmod(cas, stat.S_IREAD | stat.S_IWRITE)

    # Link found in a layer (skip when symlinks are not permitted on this system)
    real = root / 'game' / 'Data' / 'real_dir'
    real.mkdir()
    link = root / 'game' / 'Data' / 'link_dir'
    try:
        os.symlink(real, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pass
    else:
        g = suite_engine.write_gate(root, facts)
        assert not g['ok'] and g['code'] == 'link'
        assert g['message'].startswith('Link found (')
        link.rmdir() if link.is_symlink() else None

    # TOC could not be opened for writing
    orig_open = suite_engine.open if hasattr(suite_engine, 'open') else None
    real_open = open

    def bad_open(path, mode='r', *a, **k):
        if str(path) == str(toc) and 'r+b' in str(mode):
            raise PermissionError('nope')
        return real_open(path, mode, *a, **k)

    import builtins
    monkeypatch.setattr(builtins, 'open', bad_open)
    g = suite_engine.write_gate(root, facts)
    assert not g['ok'] and g['code'] == 'toc_open'
    assert g['message'] == f'The TOC file could not be opened for writing: {toc}'


def test_process_check_all_cases(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    # nhl24.exe / nhl24_new.exe / nhl24pc.exe / shadps4.exe
    for exe in ('nhl24.exe', 'nhl24_new.exe', 'nhl24pc.exe'):
        msg = suite_engine.game_problem(root, processes=lambda exe=exe: [(1, exe)], program_path=lambda pid: '')
        assert msg == 'NHL 24 is running. Close it first, then try again.'
    msg = suite_engine.game_problem(root, processes=lambda: [(1, 'SHADPS4.EXE')], program_path=lambda pid: '')
    assert msg == 'The PS4 emulator (shadps4.exe) is running. Close it first, then try again.'
    # OSError
    def raise_os():
        raise OSError('nope')
    msg = suite_engine.game_problem(root, processes=raise_os, program_path=lambda pid: '')
    assert msg == 'Windows does not say which programs run, so the game files were not touched. Try again.'
    # launcher at root
    launcher = root / 'launcher.exe'
    launcher.write_bytes(b'MZ')
    msg = suite_engine.game_problem(root, processes=lambda: [(7, 'launcher.exe')],
                                    program_path=lambda pid: str(launcher))
    assert msg == "The game's launcher is open. Close it first, then try again."
    # missing launcher.exe at a build root: normcase compare, never FileNotFoundError (m3)
    build = tmp_path / 'build'
    build.mkdir()
    candidate = str(build / 'launcher.exe')
    msg = suite_engine.game_problem(root, build_roots=[str(build)],
                                    processes=lambda: [(7, 'launcher.exe')], program_path=lambda pid: candidate)
    assert msg == "The game's launcher is open. Close it first, then try again."
    # unreadable launcher
    msg = suite_engine.game_problem(root, processes=lambda: [(7, 'launcher.exe')], program_path=lambda pid: '')
    assert msg == 'A program named launcher.exe is running and Windows does not say whose it is. Close it first.'
    # readable launcher outside any root/build is ignored
    other = tmp_path / 'elsewhere' / 'launcher.exe'
    other.parent.mkdir()
    other.write_bytes(b'MZ')
    msg = suite_engine.game_problem(root, processes=lambda: [(7, 'launcher.exe')],
                                    program_path=lambda pid: str(other))
    assert msg == ''
    # nothing running
    assert suite_engine.game_problem(root, processes=lambda: [], program_path=lambda pid: '') == ''


def test_game_facts_write_problem_composition(tmp_path, monkeypatch):
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: 'process says no')
    facts = suite_engine.game_facts(root)
    assert facts['write_problem'] == 'process says no'
    assert facts['writable'] is False and facts['read_only_reason'] == ''
    # A fast-gate refusal wins over the process message.
    eu = fake_gen4b.build_root(tmp_path / 'eu', update=True, patch_layer=True, eu=True)
    ef = suite_engine.game_facts(eu)
    assert ef['write_problem'].startswith('Your game is the EU build')
    assert ef['read_only_reason'].startswith('Your game is the EU build')
    assert ef['writable'] is False


def test_find_game_root_precedence_and_warning(tmp_path):
    setup_root = fake_gen4b.build_root(tmp_path / 'setup', update=True, patch_layer=True)
    setup_outer = setup_root
    b1 = fake_gen4b.build_root(tmp_path / 'b1', update=True, patch_layer=True)
    b2 = fake_gen4b.build_root(tmp_path / 'b2', update=True, patch_layer=True)
    builds = [{'name': 'Hilals', 'eboot': str(b1 / 'game' / 'eboot.bin'), 'root': str(b1)},
              {'name': 'Tallcedar-native', 'eboot': str(b2 / 'game' / 'eboot.bin'), 'root': str(b2)}]
    res = suite_engine.find_game_root(builds, str(setup_root))
    assert res['root'] == str(setup_outer)
    assert any('The game folder set in Settings is different from the one Hilals uses' in w for w in res['warnings'])
    # No setup -> first build
    res = suite_engine.find_game_root(builds, '')
    assert res['root'] == str(b1)
    # No valid root
    res = suite_engine.find_game_root([], '')
    assert res['root'] == '' and res['problem'] == 'No game folder was found. Set the game in Settings first.'
    empty = tmp_path / 'empty'
    empty.mkdir()
    res = suite_engine.find_game_root([], str(empty))
    assert res['problem'] == 'This folder is not an NHL24PC game folder (no game\\eboot.bin).'


# --- disk plan --------------------------------------------------------------------------------------------------------
def test_disk_plan_exact_bytes_and_messages(tmp_path, monkeypatch):
    root = tmp_path / 'root'
    root.mkdir()
    backups = tmp_path / 'backups'
    backups.mkdir()
    usage_free = {'free': 10 ** 12}

    class U:
        def __init__(self, free):
            self.free = free

    monkeypatch.setattr(suite_engine, '_same_volume', lambda a, b: True)
    p = suite_engine.disk_plan(root, 1000, 500, backups, disk_usage=lambda path: U(usage_free['free']))
    assert p['need_game'] == 1000 + suite_common.MARGIN_GAME
    assert p['need_backup'] == 500 + suite_common.MARGIN_BACKUP
    assert p['need_total'] == p['need_game'] + p['need_backup']
    assert p['same_volume'] is True and p['ok'] is True and p['message'] == ''
    usage_free['free'] = 100
    p = suite_engine.disk_plan(root, 1000, 500, backups, disk_usage=lambda path: U(100))
    assert p['ok'] is False
    assert p['message'] == (f'Not enough disk space: Overtime needs {suite_common.fmt_gb(p["need_total"])} '
                            f'({p["need_total"]} bytes) on that drive; {suite_common.fmt_gb(100)} (100 bytes) free.')

    monkeypatch.setattr(suite_engine, '_same_volume', lambda a, b: False)
    p = suite_engine.disk_plan(root, 1000, 500, backups, disk_usage=lambda path: U(10 ** 12))
    assert p['ok'] is True and p['same_volume'] is False
    p = suite_engine.disk_plan(root, 1000, 500, backups, disk_usage=lambda path: U(200))
    assert p['ok'] is False
    assert str(p['need_game']) in p['message'] and str(p['need_backup']) in p['message']
    assert 'on the game drive and' in p['message'] and 'on the backup drive;' in p['message']


# --- snapshot / lifecycle ---------------------------------------------------------------------------------------------
def test_snapshot_files_and_markers(tmp_path):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    snap = suite_engine.snapshot(root, str(backups), 'textures', 'Apply 1 texture', mod={'name': 'm'}, now=1760000000.0)
    folder = pathlib.Path(snap['dir'])
    assert folder.parent == backups
    assert folder.name == '20251009-085320'
    assert (folder / 'snapshot.json').is_file()
    assert (folder / PENDING_MARK).is_file()
    assert not (folder / RESTORED_MARK).exists()
    data = json.loads((folder / 'snapshot.json').read_text(encoding='utf-8'))
    assert data['schema'] == 1 and data['kind'] == 'textures' and data['mod'] == {'name': 'm'}
    assert [t['rel'] for t in data['tocs']] == [PATCH_TOC_REL, DATA_TOC_REL]
    assert data['tocs'][0]['copy'] == 'toc/0.toc' and (folder / 'toc' / '0.toc').is_file()
    assert (folder / 'toc' / '0.toc').read_bytes() == pathlib.Path(info['patch_toc_path']).read_bytes()
    assert (folder / 'toc' / '1.toc').read_bytes() == pathlib.Path(info['toc_path']).read_bytes()
    assert {c['rel'] for c in data['cas']} == {DATA_CAS_REL, PATCH_CAS_REL}
    for t in data['tocs']:
        assert t['sha256'] == hashlib.sha256((folder / t['copy']).read_bytes()).hexdigest()
    journal = json.loads((folder / PENDING_MARK).read_text(encoding='utf-8'))
    assert journal == {'schema': 1, 'when': 1760000000.0, 'appends': {}, 'toc_written': []}
    # Collision suffix -2
    snap2 = suite_engine.snapshot(root, str(backups), 'textures', 'again', now=1760000000.0)
    assert pathlib.Path(snap2['dir']).name == '20251009-085320-2'


# --- write transaction / planner purity / M2 / M7 ---------------------------------------------------------------------
def test_write_transaction_apply_lifecycle_and_gate_order(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path, raw=b'hello')
    root = info['root']
    backups = _backups(tmp_path)
    new_raw = b'HELLO'
    log = []

    orig_gate = suite_engine.write_gate
    orig_snapshot = suite_engine.snapshot

    def gate_spy(r, facts):
        log.append('gate')
        return orig_gate(r, facts)

    def snap_spy(*a, **k):
        log.append('snapshot')
        return orig_snapshot(*a, **k)

    orig_plan = suite_gen4b.plan_chunks

    def plan_spy(*a, **k):
        log.append('plan')
        return orig_plan(*a, **k)

    monkeypatch.setattr(suite_engine, 'write_gate', gate_spy)
    monkeypatch.setattr(suite_engine, 'snapshot', snap_spy)
    monkeypatch.setattr(suite_gen4b, 'plan_chunks', plan_spy)

    index = suite_gen4b.build_index(root)
    res = suite_gen4b.replace_chunks(root, index, [(G1, new_raw)], backups_dir=str(backups), oodle=None,
                                     **_tx_kw())
    assert res['noop'] is False and res['changed'] >= 1
    # gate before planning, before snapshot, before each append and before the TOC write
    assert log == ['gate', 'plan', 'gate', 'snapshot', 'gate', 'gate']
    folder = pathlib.Path(res['dir'])
    assert (folder / 'snapshot.json').is_file()
    assert not (folder / PENDING_MARK).exists()
    assert not (folder / RESTORED_MARK).exists()
    entries = suite_engine.read_undo(root, str(backups))['entries']
    assert len(entries) == 1 and entries[0]['dir'] == res['dir']
    assert entries[0]['toc_written'] == [DATA_TOC_REL]
    assert set(t['rel'] for t in entries[0]['toc_after']) == {PATCH_TOC_REL, DATA_TOC_REL}
    backups_scan = suite_engine.find_backups(root, str(backups))
    assert len(backups_scan['entries']) == 1
    e = backups_scan['entries'][0]
    assert e['committed'] is True and e['orphan'] is False and e['retired'] is False
    # fresh readback: read_chunk_all with fresh TOCs sees the new bytes (M5)
    fresh_idx = suite_gen4b.build_index(root)
    got = suite_gen4b.read_chunk_all(root, fresh_idx, G1)
    assert got and all(x['raw'] == new_raw for x in got)
    # data CAS grew by exactly the new stored block; patch TOC untouched
    assert pathlib.Path(info['cas_path']).read_bytes() == (fake_gen4b.stored_blocks(b'hello') + fake_gen4b.stored_blocks(new_raw))
    assert pathlib.Path(info['patch_toc_path']).read_bytes() == pathlib.Path(folder / 'toc' / '0.toc').read_bytes()


def test_empty_plan_noop_and_planner_failure_no_folder(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    index = suite_gen4b.build_index(root)

    def noop_ctx(r):
        return suite_engine.snapshot(r, str(backups), 'textures', 'no')

    # An equality-skip plan is a noop: no snapshot, no undo entry, no appends.
    res = suite_gen4b.replace_chunks(root, index, [(G1, b'hello')], backups_dir=str(backups), oodle=None,
                                     **_tx_kw())
    assert res == {'changed': 0, 'noop': True}
    assert not backups.exists()

    # A planner raising its own message creates no backup folder and propagates its message.
    def bad_planner(ctx):
        raise SuiteError('The planner said no.', 'custom')

    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root, str(backups), 'textures', 'note', bad_planner,
                                       oodle=None, **_tx_kw())
    assert str(err.value) == 'The planner said no.' and err.value.code == 'custom'
    assert not backups.exists()

    # M7: no snapshot is made before the planner returns (empty plan).
    called = {'snap': False, 'append': False}

    def fail_snapshot(*a, **k):
        called['snap'] = True
        raise AssertionError('snapshot must not be called for a noop plan')

    def fail_append(*a, **k):
        called['append'] = True
        raise AssertionError('append must not be called for a noop plan')

    monkeypatch.setattr(suite_engine, 'snapshot', fail_snapshot)
    monkeypatch.setattr(suite_engine, 'append_cas', fail_append)
    plan = suite_gen4b.plan_chunks(root, index, [(G1, b'hello')], oodle=None)
    res = suite_engine.write_transaction(root, str(backups), 'textures', 'note',
                                         lambda ctx: plan, oodle=None, **_tx_kw())
    assert res == {'changed': 0, 'noop': True}
    assert called == {'snap': False, 'append': False}
    # planner is called with a fresh index and read-only ctx helpers
    seen = {}

    def inspect_planner(ctx):
        seen['keys'] = set(ctx.keys())
        seen['index_root'] = ctx['index']['root']
        seen['toc_bytes'] = ctx['toc_bytes'](DATA_TOC_REL)
        return {'items': [], 'appends': {}, 'appended': [], 'toc_writes': {}, 'toc_before': {},
                'toc_bytes': 0, 'after_state': {'toc_after': [], 'toc_written': [], 'cas_after': []},
                'readback': lambda: None, 'changed': False}

    res = suite_engine.write_transaction(root, str(backups), 'textures', 'note', inspect_planner,
                                         oodle=None, **_tx_kw())
    assert res == {'changed': 0, 'noop': True}
    assert seen['index_root'] == os.path.abspath(str(root))
    assert seen['toc_bytes'] == pathlib.Path(info['toc_path']).read_bytes()
    assert {'index', 'oodle', 'progress', 'cancelled', 'cache_dir', 'read_location', 'toc_bytes'} <= seen['keys']


def test_m7_planner_no_writes_before_snapshot_and_no_folder_on_raise(tmp_path, monkeypatch):
    import builtins
    info = _chunk_root(tmp_path, raw=b'hello')
    root = info['root']
    backups = _backups(tmp_path)
    writes = []
    real_open = builtins.open

    def log_open(file, mode='r', *a, **k):
        if any(flag in str(mode) for flag in ('w', 'a', 'x')):
            writes.append(('open', str(file), str(mode)))
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(builtins, 'open', log_open)

    orig_append = suite_engine.append_cas

    def log_append(path, data):
        writes.append(('append_cas', str(path)))
        return orig_append(path, data)

    monkeypatch.setattr(suite_engine, 'append_cas', log_append)

    orig_atomic = suite_common.write_atomic

    def log_atomic(path, data, **kw):
        writes.append(('write_atomic', str(path)))
        return orig_atomic(path, data, **kw)

    monkeypatch.setattr(suite_common, 'write_atomic', log_atomic)

    orig_replace = durable.replace

    def log_replace(src, dst):
        writes.append(('durable.replace', str(dst)))
        return orig_replace(src, dst)

    monkeypatch.setattr(durable, 'replace', log_replace)

    at_snapshot = []
    orig_snapshot = suite_engine.snapshot

    def snapshot_spy(*a, **k):
        at_snapshot.append(list(writes))
        return orig_snapshot(*a, **k)

    monkeypatch.setattr(suite_engine, 'snapshot', snapshot_spy)

    def planner(ctx):
        return suite_gen4b.plan_chunks(root, ctx['index'], [(G1, b'HELLO')], oodle=None)

    res = suite_engine.write_transaction(root, str(backups), 'textures', 'note', planner,
                                         oodle=None, **_tx_kw())
    assert res['noop'] is False
    assert len(at_snapshot) == 1 and at_snapshot[0] == []
    # The log wrappers really do see the post-snapshot executor writes.
    assert any(item[0] == 'write_atomic' for item in writes)
    assert any(item[0] == 'append_cas' for item in writes)

    # A planner calling plan_chunks before raising writes nothing and creates no backup folder.
    info2 = _chunk_root(tmp_path, name='root_m7_raise', raw=b'hello')
    backups2 = _backups(tmp_path / 'r_m7_raise')
    writes.clear()
    at_snapshot.clear()

    def bad_planner(ctx):
        suite_gen4b.plan_chunks(info2['root'], ctx['index'], [(G1, b'WORLD')], oodle=None)
        raise SuiteError('The planner said no.', 'custom')

    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(info2['root'], str(backups2), 'textures', 'note', bad_planner,
                                       oodle=None, **_tx_kw())
    assert str(err.value) == 'The planner said no.' and err.value.code == 'custom'
    assert writes == []
    assert at_snapshot == []
    assert not backups2.exists()


def test_m2_fresh_index_keyed_on_current_toc(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path, raw=b'hello')
    root = info['root']
    backups = _backups(tmp_path)
    cache_dir = tmp_path / 'cache'
    # Fill the cache for the current TOC state.
    old_index = suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert old_index['toc_refs'][G1][0]['offset'] == 0
    # Move the chunk in the CAS and repoint the TOC (new TOC mtime/size state).
    cas_path = pathlib.Path(info['cas_path'])
    stored = fake_gen4b.stored_blocks(b'world')
    cas_path.write_bytes(fake_gen4b.stored_blocks(b'hello') + stored)
    toc = TocFile.load(pathlib.Path(info['toc_path']).read_bytes())
    toc.repoint(toc.find(G1)['loc_pos'], len(fake_gen4b.stored_blocks(b'hello')), len(stored))
    pathlib.Path(info['toc_path']).write_bytes(toc.to_bytes())
    seen = {}

    def planner(ctx):
        seen['off'] = ctx['index']['toc_refs'][G1][0]['offset']
        return {'items': [], 'appends': {}, 'appended': [], 'toc_writes': {}, 'toc_before': {},
                'toc_bytes': 0, 'after_state': {'toc_after': [], 'toc_written': [], 'cas_after': []},
                'readback': lambda: None, 'changed': False}

    res = suite_engine.write_transaction(root, str(backups), 'textures', 'note', planner,
                                         oodle=None, cache_dir=str(cache_dir), **_tx_kw())
    assert res == {'changed': 0, 'noop': True}
    assert seen['off'] == len(fake_gen4b.stored_blocks(b'hello'))


def test_write_checks_before_snapshot_and_on_each_append(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)

    # (a) gate failure before planning: planner never runs, no folder
    bad_facts = {'shape_ok': True, 'title': 'CUSA37933', 'region': 'us', 'version': '01.60',
                 'update': '01.60', 'product_code': 'CUSA37933', 'has_update': True, 'patch_layer': True}
    called = {'plan': False}

    def planner(ctx):
        called['plan'] = True
        return {'items': [], 'appends': {}, 'appended': [], 'toc_writes': {}, 'toc_before': {},
                'toc_bytes': 0, 'after_state': {'toc_after': [], 'toc_written': [], 'cas_after': []},
                'readback': lambda: None, 'changed': False}

    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root, str(backups), 'textures', 'n', planner, oodle=None,
                                       facts_fn=lambda r: bad_facts, processes=lambda: [],
                                       program_path=lambda pid: '')
    assert 'US 01.60 build' in str(err.value) and called['plan'] is False and not backups.exists()

    # (b) second gate (before snapshot) refuses -> planner ran, no backup folder
    calls = {'n': 0}
    orig_gate = suite_engine.write_gate

    def gate_second_fails(r, facts):
        calls['n'] += 1
        if calls['n'] >= 2:
            return {'ok': False, 'code': 'eu', 'message': 'stop now'}
        return orig_gate(r, facts)

    monkeypatch.setattr(suite_engine, 'write_gate', gate_second_fails)
    idx = suite_gen4b.build_index(root)
    plan = suite_gen4b.plan_chunks(root, idx, [(G1, b'HELLO')], oodle=None)
    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root, str(backups), 'textures', 'n', lambda ctx: plan,
                                       oodle=None, **_tx_kw())
    assert str(err.value) == 'stop now'
    assert not backups.exists()

    # (c) process re-check fails before snapshot
    monkeypatch.setattr(suite_engine, 'write_gate', orig_gate)
    calls = {'n': 0}

    def proc_second_fails(r, build_roots=None, processes=None, program_path=None):
        calls['n'] += 1
        if calls['n'] >= 2:
            return 'NHL 24 is running. Close it first, then try again.'
        return ''

    monkeypatch.setattr(suite_engine, 'game_problem', proc_second_fails)
    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root, str(backups), 'textures', 'n', lambda ctx: plan,
                                       oodle=None, **_tx_kw())
    assert str(err.value) == 'NHL 24 is running. Close it first, then try again.'
    assert not backups.exists()

    # (d) failure just before an append (after snapshot) rolls back and puts files back
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: '')
    calls = {'n': 0}

    def gate_fails_at_append(r, facts):
        calls['n'] += 1
        if calls['n'] >= 3:
            return {'ok': False, 'code': 'mods_installed', 'message': 'stop at write'}
        return orig_gate(r, facts)

    monkeypatch.setattr(suite_engine, 'write_gate', gate_fails_at_append)
    before_toc = pathlib.Path(info['toc_path']).read_bytes()
    before_cas = pathlib.Path(info['cas_path']).read_bytes()
    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root, str(backups), 'textures', 'n', lambda ctx: plan,
                                       oodle=None, **_tx_kw())
    assert str(err.value) == 'stop at write The stock files were put back.'
    assert pathlib.Path(info['toc_path']).read_bytes() == before_toc
    assert pathlib.Path(info['cas_path']).read_bytes() == before_cas
    folders = list(backups.iterdir())
    assert len(folders) == 1
    assert (folders[0] / RESTORED_MARK).is_file() and not (folders[0] / PENDING_MARK).exists()
    assert suite_engine.read_undo(root, str(backups))['entries'] == []


def test_disk_plan_from_exact_planned_growth(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path, raw=b'hello')
    root = info['root']
    backups = _backups(tmp_path)
    captured = {}
    orig = suite_engine.disk_plan

    def spy(r, growth, toc_bytes, backups_dir, disk_usage=None):
        captured['growth'] = growth
        captured['toc_bytes'] = toc_bytes
        return orig(r, growth, toc_bytes, backups_dir, disk_usage=disk_usage)

    monkeypatch.setattr(suite_engine, 'disk_plan', spy)
    index = suite_gen4b.build_index(root)
    new_raw = b'HELLO'
    expected_new_stored = fake_gen4b.stored_blocks(new_raw)
    res = suite_gen4b.replace_chunks(root, index, [(G1, new_raw)], backups_dir=str(backups),
                                     oodle=None, **_tx_kw())
    assert res['noop'] is False
    assert captured['growth'] == len(expected_new_stored)
    toc_sizes = sum(p.stat().st_size for p in (pathlib.Path(info['toc_path']),
                                               pathlib.Path(info['patch_toc_path'])))
    assert captured['toc_bytes'] == toc_sizes

    # A disk refusal happens before snapshot (no backup folder).
    info2 = _chunk_root(tmp_path, name='root2', raw=b'hello')
    b2 = _backups(tmp_path / 'r2')
    monkeypatch.setattr(suite_engine, 'disk_plan', lambda *a, **k: {
        'need_game': 1, 'need_backup': 1, 'same_volume': True, 'need_total': 2,
        'free_game': 0, 'free_backup': 0, 'ok': False, 'message': 'Not enough disk space: nope.'})
    idx2 = suite_gen4b.build_index(info2['root'])
    with pytest.raises(SuiteError) as err:
        suite_gen4b.replace_chunks(info2['root'], idx2, [(G1, b'HELLO')], backups_dir=str(b2),
                                   oodle=None, **_tx_kw())
    assert str(err.value) == 'Not enough disk space: nope.' and not b2.exists()


def test_rollback_injected_failures_and_journal(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path, raw=b'hello')
    root = info['root']
    backups = _backups(tmp_path)
    orig_append = suite_engine.append_cas

    def append_then_fail(path, data):
        orig_append(path, data)
        raise RuntimeError('injected append failure')

    monkeypatch.setattr(suite_engine, 'append_cas', append_then_fail)
    index = suite_gen4b.build_index(root)
    before_toc = pathlib.Path(info['toc_path']).read_bytes()
    before_cas = pathlib.Path(info['cas_path']).read_bytes()
    with pytest.raises(SuiteError) as err:
        suite_gen4b.replace_chunks(root, index, [(G1, b'HELLO')], backups_dir=str(backups),
                                   oodle=None, **_tx_kw())
    assert str(err.value).endswith('The stock files were put back.')
    assert pathlib.Path(info['toc_path']).read_bytes() == before_toc
    assert pathlib.Path(info['cas_path']).read_bytes() == before_cas
    folder = next(backups.iterdir())
    restored = json.loads((folder / RESTORED_MARK).read_text(encoding='utf-8'))
    assert restored['reason'] == 'rollback'
    assert not (folder / PENDING_MARK).exists()
    assert suite_engine.find_backups(root, str(backups))['entries'][0]['orphan'] is False

    # Failure after the TOC write (readback raises): both CAS and TOC are put back.
    monkeypatch.setattr(suite_engine, 'append_cas', orig_append)
    info2 = _chunk_root(tmp_path, name='root2', raw=b'hello')
    root2 = info2['root']
    backups2 = _backups(tmp_path / 'r2')
    idx2 = suite_gen4b.build_index(root2)

    def planner(ctx):
        plan = suite_gen4b.plan_chunks(root2, idx2, [(G1, b'HELLO')], oodle=None)

        def bad_readback():
            raise SuiteError('The game files did not read back as what Overtime wrote. The stock files were put back.',
                             'readback')
        plan['readback'] = bad_readback
        return plan

    before_toc2 = pathlib.Path(info2['toc_path']).read_bytes()
    before_cas2 = pathlib.Path(info2['cas_path']).read_bytes()
    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root2, str(backups2), 'textures', 'n', planner, oodle=None, **_tx_kw())
    assert 'did not read back' in str(err.value) and str(err.value).endswith('The stock files were put back.')
    assert pathlib.Path(info2['toc_path']).read_bytes() == before_toc2
    assert pathlib.Path(info2['cas_path']).read_bytes() == before_cas2


def test_rollback_failure_keeps_pending(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    orig_append = suite_engine.append_cas

    def append_then_fail(path, data):
        orig_append(path, data)
        raise RuntimeError('injected')

    def rollback_fails(*a, **k):
        raise SuiteError('rollback broke', 'rollback')

    monkeypatch.setattr(suite_engine, 'append_cas', append_then_fail)
    monkeypatch.setattr(suite_engine, 'rollback', rollback_fails)
    index = suite_gen4b.build_index(root)
    with pytest.raises(SuiteError) as err:
        suite_gen4b.replace_chunks(root, index, [(G1, b'HELLO')], backups_dir=str(backups),
                                   oodle=None, **_tx_kw())
    assert str(err.value).startswith('Overtime could not put the stock files back. The backup is kept at '
                                     'backups\\suite\\')
    assert 'use Undo or Restore stock to try again.' in str(err.value)
    folder = next(backups.iterdir())
    assert (folder / PENDING_MARK).is_file()
    assert not (folder / RESTORED_MARK).exists()
    scan = suite_engine.find_backups(root, str(backups))
    assert scan['entries'][0]['orphan'] is True


def test_cancel_before_snapshot_and_before_first_write(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    index = suite_gen4b.build_index(root)
    # Before snapshot: cancelled at the start -> nothing changed, no folder.
    with pytest.raises(Cancelled) as err:
        suite_gen4b.replace_chunks(root, index, [(G1, b'HELLO')], backups_dir=str(backups),
                                   oodle=None, cancelled=lambda: True, **_tx_kw())
    assert str(err.value) == 'Cancelled. Nothing was changed.'
    assert not backups.exists()

    # After snapshot, before the first write: retire the folder with restored.txt (reason cancel).
    state = {'after_snap': False}
    orig_snapshot = suite_engine.snapshot

    def snap_then_flag(*a, **k):
        snap = orig_snapshot(*a, **k)
        state['after_snap'] = True
        return snap

    monkeypatch.setattr(suite_engine, 'snapshot', snap_then_flag)
    before_cas = pathlib.Path(info['cas_path']).read_bytes()
    before_toc = pathlib.Path(info['toc_path']).read_bytes()
    with pytest.raises(Cancelled) as err:
        suite_gen4b.replace_chunks(root, index, [(G1, b'HELLO')], backups_dir=str(backups),
                                   oodle=None, cancelled=lambda: state['after_snap'], **_tx_kw())
    assert str(err.value) == 'Cancelled. Nothing was changed.'
    folder = next(backups.iterdir())
    restored = json.loads((folder / RESTORED_MARK).read_text(encoding='utf-8'))
    assert restored['reason'] == 'cancel'
    assert not (folder / PENDING_MARK).exists()
    assert pathlib.Path(info['cas_path']).read_bytes() == before_cas
    assert pathlib.Path(info['toc_path']).read_bytes() == before_toc
    scan = suite_engine.find_backups(root, str(backups))
    assert scan['entries'][0]['orphan'] is False and scan['entries'][0]['retired'] is True
    assert suite_engine.read_undo(root, str(backups))['entries'] == []


# --- undo / restore stock ---------------------------------------------------------------------------------------------
def test_undo_single_and_multi_entry_lifecycle(tmp_path):
    info = _chunk_root(tmp_path, raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path)
    stock_toc = pathlib.Path(info['toc_path']).read_bytes()
    stock_cas = pathlib.Path(info['cas_path']).read_bytes()
    _apply(info, b'11111', backups)
    assert pathlib.Path(info['cas_path']).read_bytes().endswith(fake_gen4b.stored_blocks(b'11111'))
    _apply(info, b'22222', backups)
    entries = suite_engine.read_undo(root, str(backups))['entries']
    assert len(entries) == 2
    r1 = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert r1['outcome'] == 'undone' and 'before: Replace 1 chunk(s).' in r1['message']
    got = suite_gen4b.read_chunk_all(root, suite_gen4b.build_index(root), G1)[0]['raw']
    assert got == b'11111'
    assert len(suite_engine.read_undo(root, str(backups))['entries']) == 1
    r2 = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert r2['outcome'] == 'undone'
    assert pathlib.Path(info['toc_path']).read_bytes() == stock_toc
    assert pathlib.Path(info['cas_path']).read_bytes() == stock_cas
    assert suite_engine.read_undo(root, str(backups))['entries'] == []
    scan = suite_engine.find_backups(root, str(backups))
    assert all(not e['orphan'] for e in scan['entries'])
    assert all((pathlib.Path(e['dir']) / RESTORED_MARK).is_file() for e in scan['entries'])
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert str(err.value) == 'There is nothing to undo for this game folder.'


def test_orphan_first_mixed_undo_cases(tmp_path):
    info = _chunk_root(tmp_path, raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path)

    # Case 1: commit A, then crash B at snapshot (nothing written).
    _apply(info, b'11111', backups)
    after_a_toc = pathlib.Path(info['toc_path']).read_bytes()
    after_a_cas = pathlib.Path(info['cas_path']).read_bytes()
    snap_b = suite_engine.snapshot(root, str(backups), 'textures', 'B', now=1760000100.0)
    scan = suite_engine.find_backups(root, str(backups))
    orphans = [e for e in scan['entries'] if e['orphan']]
    assert len(orphans) == 1 and orphans[0]['dir'] == snap_b['dir']
    res = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert res['outcome'] == 'nothing-written'
    assert res['message'] == 'The unfinished change had not written anything. Nothing was changed.'
    # A stays
    assert len(suite_engine.read_undo(root, str(backups))['entries']) == 1
    assert pathlib.Path(info['toc_path']).read_bytes() == after_a_toc
    assert pathlib.Path(info['cas_path']).read_bytes() == after_a_cas
    assert suite_engine.find_backups(root, str(backups))['entries'][0]['orphan'] is False
    res = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert res['outcome'] == 'undone'

    # Case 2: commit A, then crash B after a partial CAS append.
    info = _chunk_root(tmp_path, name='root2', raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path / 'r2')
    _apply(info, b'11111', backups)
    after_a_len = pathlib.Path(info['cas_path']).stat().st_size
    after_a_toc = pathlib.Path(info['toc_path']).read_bytes()
    snap_b = suite_engine.snapshot(root, str(backups), 'textures', 'B', now=1760000200.0)
    cas_path = pathlib.Path(info['cas_path'])
    with open(cas_path, 'ab') as f:
        f.write(b'ORPHANBYTES')
    after_b_len = cas_path.stat().st_size
    suite_engine._write_journal(snap_b['dir'], {
        'schema': 1, 'when': snap_b['when'],
        'appends': {DATA_CAS_REL: {'before': after_a_len, 'after': after_b_len}},
        'toc_written': [],
    })
    res = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert res['outcome'] == 'restored'
    assert res['message'] == 'Put the game back to how it was before the unfinished change.'
    assert cas_path.stat().st_size == after_a_len
    assert pathlib.Path(info['toc_path']).read_bytes() == after_a_toc
    assert len(suite_engine.read_undo(root, str(backups))['entries']) == 1
    assert suite_engine.find_backups(root, str(backups))['entries'][0]['orphan'] is False
    # Second undo reverts A.
    res2 = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert res2['outcome'] == 'undone'
    assert suite_engine.read_undo(root, str(backups))['entries'] == []

    # Case 3: commit A, then crash B after writing the TOC.
    info = _chunk_root(tmp_path, name='root3', raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path / 'r3')
    _apply(info, b'11111', backups)
    after_a_toc = pathlib.Path(info['toc_path']).read_bytes()
    snap_b = suite_engine.snapshot(root, str(backups), 'textures', 'B', now=1760000300.0)
    partial_toc = after_a_toc + b'PARTIAL'
    pathlib.Path(info['toc_path']).write_bytes(partial_toc)
    suite_engine._write_journal(snap_b['dir'], {
        'schema': 1, 'when': snap_b['when'], 'appends': {}, 'toc_written': [DATA_TOC_REL]})
    res = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert res['outcome'] == 'restored'
    assert pathlib.Path(info['toc_path']).read_bytes() == after_a_toc
    assert len(suite_engine.read_undo(root, str(backups))['entries']) == 1
    res2 = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert res2['outcome'] == 'undone'


def test_untouched_toc_guard_undo_restore_override_and_rollback(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path, raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path)
    stock_data_toc = pathlib.Path(info['toc_path']).read_bytes()
    stock_patch_toc = pathlib.Path(info['patch_toc_path']).read_bytes()
    stock_cas = pathlib.Path(info['cas_path']).read_bytes()
    _apply(info, b'11111', backups)
    entries = suite_engine.read_undo(root, str(backups))['entries']
    entry = entries[-1]
    assert entry['toc_written'] == [DATA_TOC_REL]
    rels = [t['rel'] for t in entry['toc_after']]
    assert DATA_TOC_REL in rels and PATCH_TOC_REL in rels
    ok, changed = suite_engine.matches_after(root, entry)
    assert ok is True and changed == []

    # Another tool changes untouched TOC B.
    foreign_b = fake_gen4b.toc_bytes(chunks=[
        {'guid': G2, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': 8}])
    pathlib.Path(info['patch_toc_path']).write_bytes(foreign_b)
    ok, changed = suite_engine.matches_after(root, entry)
    assert ok is False and changed == [PATCH_TOC_REL]
    applied_data_toc = pathlib.Path(info['toc_path']).read_bytes()
    cas_after = pathlib.Path(info['cas_path']).read_bytes()

    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert str(err.value) == ('The game files changed after that change was applied, so Overtime will not undo it. '
                              'Undo only the newest change.')
    assert pathlib.Path(info['toc_path']).read_bytes() == applied_data_toc
    assert pathlib.Path(info['patch_toc_path']).read_bytes() == foreign_b
    assert pathlib.Path(info['cas_path']).read_bytes() == cas_after
    # Nothing written: no restored marker yet
    for e in suite_engine.find_backups(root, str(backups))['entries']:
        assert not (pathlib.Path(e['dir']) / RESTORED_MARK).exists()

    with pytest.raises(RestoreConflict) as err:
        suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert err.value.changed == [PATCH_TOC_REL]
    assert str(err.value) == (
        'The game files changed after Overtime last wrote them '
        f'({PATCH_TOC_REL}), so Overtime will not put the stock files back over them. Revert the other change first, '
        'or confirm to restore the stock files anyway.')
    assert pathlib.Path(info['toc_path']).read_bytes() == applied_data_toc
    assert pathlib.Path(info['patch_toc_path']).read_bytes() == foreign_b
    assert pathlib.Path(info['cas_path']).read_bytes() == cas_after

    res = suite_engine.restore_stock(root, str(backups), override=True, **_tx_kw())
    assert res['message'] == 'Put the stock game files back (2 TOC file(s) restored).'
    assert pathlib.Path(info['toc_path']).read_bytes() == stock_data_toc
    assert pathlib.Path(info['patch_toc_path']).read_bytes() == stock_patch_toc
    assert pathlib.Path(info['cas_path']).read_bytes() == stock_cas
    assert suite_engine.read_undo(root, str(backups))['entries'] == []
    scan = suite_engine.find_backups(root, str(backups))
    assert all(not e['orphan'] for e in scan['entries'])
    assert all((pathlib.Path(e['dir']) / RESTORED_MARK).is_file() for e in scan['entries'])

    # Rollback journal leaves an untouched TOC edited by another tool alone.
    info2 = _chunk_root(tmp_path, name='root2', raw=b'00000')
    root2 = info2['root']
    backups2 = _backups(tmp_path / 'r2')
    idx2 = suite_gen4b.build_index(root2)
    orig_snapshot = suite_engine.snapshot

    def snap_edit_b(*a, **k):
        snap = orig_snapshot(*a, **k)
        pathlib.Path(info2['patch_toc_path']).write_bytes(foreign_b)
        return snap

    plan = suite_gen4b.plan_chunks(root2, idx2, [(G1, b'11111')], oodle=None)

    def bad_rb():
        raise SuiteError('readback failed. The stock files were put back.', 'readback')

    plan['readback'] = bad_rb
    monkeypatch.setattr(suite_engine, 'snapshot', snap_edit_b)
    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root2, str(backups2), 'textures', 'n', lambda ctx: plan,
                                       oodle=None, **_tx_kw())
    assert str(err.value).endswith('The stock files were put back.')
    assert pathlib.Path(info2['toc_path']).read_bytes() == stock_data_toc
    assert pathlib.Path(info2['patch_toc_path']).read_bytes() == foreign_b
    folder = next(backups2.iterdir())
    assert json.loads((folder / RESTORED_MARK).read_text(encoding='utf-8'))['reason'] == 'rollback'


def test_orphan_journal_restores_only_journaled_and_restore_c_m1(tmp_path):
    info = _chunk_root(tmp_path, raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path)

    # Orphan journal: crash after writing A while another tool later changes B.
    snap = suite_engine.snapshot(root, str(backups), 'textures', 'A', now=1000.0)
    stock_a = pathlib.Path(info['toc_path']).read_bytes()
    stock_b = pathlib.Path(info['patch_toc_path']).read_bytes()
    new_a = fake_gen4b.toc_bytes(chunks=[
        {'guid': G1, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': 8}])
    pathlib.Path(info['toc_path']).write_bytes(new_a)
    foreign_b = fake_gen4b.toc_bytes(chunks=[
        {'guid': G2, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': 8}])
    pathlib.Path(info['patch_toc_path']).write_bytes(foreign_b)
    suite_engine._write_journal(snap['dir'], {
        'schema': 1, 'when': snap['when'], 'appends': {}, 'toc_written': [DATA_TOC_REL]})
    res = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert res['outcome'] == 'restored'
    assert pathlib.Path(info['toc_path']).read_bytes() == stock_a
    assert pathlib.Path(info['patch_toc_path']).read_bytes() == foreign_b
    assert (pathlib.Path(snap['dir']) / RESTORED_MARK).is_file()

    # C-M1 orphan-only foreign append: longer CAS -> RestoreConflict, override restores.
    info = _chunk_root(tmp_path, name='root2', raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path / 'r2')
    stock_toc = pathlib.Path(info['toc_path']).read_bytes()
    stock_cas = pathlib.Path(info['cas_path']).read_bytes()
    snap = suite_engine.snapshot(root, str(backups), 'textures', 'A', now=1000.0)
    cas_path = pathlib.Path(info['cas_path'])
    with open(cas_path, 'ab') as f:
        f.write(b'FOREIGN')
    longer = cas_path.read_bytes()
    with pytest.raises(RestoreConflict) as err:
        suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert err.value.changed == [DATA_CAS_REL]
    assert 'Revert the other change first, or confirm to restore the stock files anyway.' in str(err.value)
    assert cas_path.read_bytes() == longer
    assert not (pathlib.Path(snap['dir']) / RESTORED_MARK).exists()
    res = suite_engine.restore_stock(root, str(backups), override=True, **_tx_kw())
    assert cas_path.read_bytes() == stock_cas
    assert pathlib.Path(info['toc_path']).read_bytes() == stock_toc
    assert res['message'] == 'Put the stock game files back (0 TOC file(s) restored).'
    assert (pathlib.Path(snap['dir']) / RESTORED_MARK).is_file()

    # Journaled append at the recorded after length restores normally.
    info = _chunk_root(tmp_path, name='root3', raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path / 'r3')
    stock_cas = pathlib.Path(info['cas_path']).read_bytes()
    snap = suite_engine.snapshot(root, str(backups), 'textures', 'A', now=1000.0)
    before = len(stock_cas)
    cas_path = pathlib.Path(info['cas_path'])
    with open(cas_path, 'ab') as f:
        f.write(b'JOURNALED')
    after = cas_path.stat().st_size
    suite_engine._write_journal(snap['dir'], {
        'schema': 1, 'when': snap['when'],
        'appends': {DATA_CAS_REL: {'before': before, 'after': after}}, 'toc_written': []})
    res = suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert cas_path.read_bytes() == stock_cas
    assert res['message'].startswith('Put the stock game files back')

    # Orphan shorter CAS refused even with override.
    info = _chunk_root(tmp_path, name='root4', raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path / 'r4')
    snap = suite_engine.snapshot(root, str(backups), 'textures', 'A', now=1000.0)
    cas_path = pathlib.Path(info['cas_path'])
    with open(cas_path, 'r+b') as f:
        f.truncate(1)
    with pytest.raises(SuiteError) as err:
        suite_engine.restore_stock(root, str(backups), override=True, **_tx_kw())
    assert str(err.value) == ("The game's CAS files are shorter than when Overtime changed them, so they cannot be "
                              "put back safely. Nothing was changed.")
    assert err.value.code == 'cas_shorter'

    # Orphan-only unjournaled TOC changed -> RestoreConflict listing the TOC.
    info = _chunk_root(tmp_path, name='root5', raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path / 'r5')
    snap = suite_engine.snapshot(root, str(backups), 'textures', 'A', now=1000.0)
    pathlib.Path(info['toc_path']).write_bytes(new_a)
    with pytest.raises(RestoreConflict) as err:
        suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert err.value.changed == [DATA_TOC_REL]


def test_restore_guard_appended_cas_and_shorter_cas(tmp_path):
    info = _chunk_root(tmp_path, raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path)
    stock_cas = pathlib.Path(info['cas_path']).read_bytes()
    _apply(info, b'11111', backups)
    cas_path = pathlib.Path(info['cas_path'])
    with open(cas_path, 'ab') as f:
        f.write(b'FOREIGN')
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert err.value.code == 'undo_conflict'
    with pytest.raises(RestoreConflict) as err:
        suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert err.value.changed == [DATA_CAS_REL]
    res = suite_engine.restore_stock(root, str(backups), override=True, **_tx_kw())
    assert res['ok'] is True
    assert cas_path.read_bytes() == stock_cas

    # Shorter CAS: undo refuses with the shorter-CAS message.
    info = _chunk_root(tmp_path, name='root2', raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path / 'r2')
    _apply(info, b'11111', backups)
    cas_path = pathlib.Path(info['cas_path'])
    with open(cas_path, 'r+b') as f:
        f.truncate(1)
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert err.value.code == 'cas_shorter'


def test_corrupt_undo_and_missing_snapshot_m9(tmp_path):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    backups.mkdir(parents=True)
    undo_path = _undo_file(root, backups)
    undo_path.write_bytes(b'not json at all')
    undo = suite_engine.read_undo(root, str(backups))
    assert undo['entries'] == [] and undo['problem'] != ''
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert str(err.value) == ("Overtime's backup for this change is missing or damaged (the undo list could not be "
                              "read). Nothing was changed.")
    with pytest.raises(SuiteError) as err:
        suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert str(err.value).startswith("Overtime's backup for this change is missing or damaged (")
    assert not list(backups.glob('*/restored.txt'))

    # Undo entry referencing a missing snapshot folder is damaged, never "no entries".
    snap = suite_engine.snapshot(root, str(backups), 'textures', 'A', now=1000.0)
    entry = _entry(root, backups, snap, [{'rel': t['rel'], 'sha256': t['sha256']} for t in snap['tocs']],
                   [], [{'rel': c['rel'], 'length': c['length']} for c in snap['cas']])
    import shutil
    shutil.rmtree(snap['dir'])
    _write_undo_raw(root, backups, [entry])
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert str(err.value) == ("Overtime's backup for this change is missing or damaged (the backup folder is "
                              "missing). Nothing was changed.")
    with pytest.raises(SuiteError) as err:
        suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert str(err.value).startswith("Overtime's backup for this change is missing or damaged (")

    # Missing TOC copy inside a valid snapshot folder.
    info2 = _chunk_root(tmp_path, name='root2')
    root2 = info2['root']
    backups2 = _backups(tmp_path / 'r2')
    snap2 = suite_engine.snapshot(root2, str(backups2), 'textures', 'A', now=1000.0)
    entry2 = _entry(root2, backups2, snap2, [{'rel': t['rel'], 'sha256': t['sha256']} for t in snap2['tocs']],
                    [], [{'rel': c['rel'], 'length': c['length']} for c in snap2['cas']])
    _write_undo_raw(root2, backups2, [entry2])
    (pathlib.Path(snap2['dir']) / 'toc' / '0.toc').unlink()
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root2, str(backups2), **_tx_kw())
    assert str(err.value).startswith("Overtime's backup for this change is missing or damaged (")


def test_tampered_snapshot_containment_m6(tmp_path):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    _apply(info, b'11111', backups)
    undo = suite_engine.read_undo(root, str(backups))
    entry = undo['entries'][-1]
    snap_folder = pathlib.Path(entry['dir'])
    # 1) toc[].copy traversal in snapshot.json
    snap_data = json.loads((snap_folder / 'snapshot.json').read_text(encoding='utf-8'))
    original = json.dumps(snap_data)
    snap_data['tocs'][0]['copy'] = '../evil.toc'
    (snap_folder / 'snapshot.json').write_text(json.dumps(snap_data), encoding='utf-8')
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert str(err.value).startswith("Overtime's backup for this change is missing or damaged (")
    assert 'Nothing was changed.' in str(err.value)
    (snap_folder / 'snapshot.json').write_text(original, encoding='utf-8')

    # 2) undo entry dir is not a direct plain child of backups_dir
    outside = tmp_path / 'outside' / 'snap'
    outside.mkdir(parents=True)
    entry2 = dict(entry)
    entry2['dir'] = str(outside)
    _write_undo_raw(root, backups, [entry2])
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert str(err.value).startswith("Overtime's backup for this change is missing or damaged (")
    assert not (outside / RESTORED_MARK).exists()

    # 3) toc copy symlink (if permitted)
    real = tmp_path / 'elsewhere.toc'
    real.write_bytes(b'x')
    copy_path = snap_folder / 'toc' / '0.toc'
    copy_path.unlink()
    try:
        os.symlink(real, copy_path)
    except (OSError, NotImplementedError):
        copy_path.write_bytes(b'x')
    _write_undo_raw(root, backups, [entry])
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert str(err.value).startswith("Overtime's backup for this change is missing or damaged (")


def test_malformed_pending_journal_and_only_real_crash_is_interrupted(tmp_path):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    snap = suite_engine.snapshot(root, str(backups), 'textures', 'A', now=1000.0)
    pathlib.Path(snap['dir'], PENDING_MARK).write_text('{bad json', encoding='utf-8')
    scan = suite_engine.find_backups(root, str(backups))
    e = scan['entries'][0]
    assert e['orphan'] is True and e['journal_problem']
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert str(err.value).startswith("Overtime's backup for this change is missing or damaged (")
    with pytest.raises(SuiteError) as err:
        suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert str(err.value).startswith("Overtime's backup for this change is missing or damaged (")
    assert (pathlib.Path(snap['dir']) / PENDING_MARK).is_file()
    assert not (pathlib.Path(snap['dir']) / RESTORED_MARK).exists()

    # After a normal apply+undo the folder is retired, never interrupted.
    info2 = _chunk_root(tmp_path, name='root2')
    root2 = info2['root']
    backups2 = _backups(tmp_path / 'r2')
    _apply(info2, b'11111', backups2)
    suite_engine.undo_last(root2, str(backups2), **_tx_kw())
    scan2 = suite_engine.find_backups(root2, str(backups2))
    assert all(not e['orphan'] for e in scan2['entries'])
    assert all(e['retired'] for e in scan2['entries'])


# --- engine-level gating (m14) ----------------------------------------------------------------------------------------
def test_m14_engine_level_gate_on_undo_and_restore(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path, raw=b'00000')
    root = info['root']
    backups = _backups(tmp_path)
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app'))
    _apply(info, b'11111', backups)
    applied_cas = pathlib.Path(info['cas_path']).read_bytes()

    # Parent Mods state installed no longer blocks Suite undo/restore (layered writes are allowed).
    mods = tmp_path / 'app' / 'backups' / 'mods' / '20261223-000000'
    mods.mkdir(parents=True)
    (mods / 'state.json').write_text(json.dumps({'root': str(root), 'status': 'installed'}), encoding='utf-8')
    res = suite_engine.undo_last(root, str(backups), processes=lambda: [], program_path=lambda pid: '')
    assert res['outcome'] == 'undone'
    assert pathlib.Path(info['cas_path']).read_bytes() == fake_gen4b.stored_blocks(b'00000')

    # Game running still refuses; then clear and undo succeeds.
    (mods / 'state.json').unlink()
    _apply(info, b'11111', backups)
    applied_cas = pathlib.Path(info['cas_path']).read_bytes()
    with pytest.raises(SuiteError) as err:
        suite_engine.undo_last(root, str(backups), processes=lambda: [(1, 'nhl24.exe')],
                               program_path=lambda pid: '')
    assert str(err.value) == 'NHL 24 is running. Close it first, then try again.'
    assert pathlib.Path(info['cas_path']).read_bytes() == applied_cas
    with pytest.raises(SuiteError) as err:
        suite_engine.restore_stock(root, str(backups), processes=lambda: [(1, 'nhl24.exe')],
                                   program_path=lambda pid: '')
    assert str(err.value) == 'NHL 24 is running. Close it first, then try again.'
    assert pathlib.Path(info['cas_path']).read_bytes() == applied_cas
    res = suite_engine.undo_last(root, str(backups), processes=lambda: [], program_path=lambda pid: '')
    assert res['outcome'] == 'undone'
    assert pathlib.Path(info['cas_path']).read_bytes() == fake_gen4b.stored_blocks(b'00000')


# --- path safety / protected paths ------------------------------------------------------------------------------------
def test_safe_rel_and_protected_paths_in_plan(tmp_path):
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    plain = root / 'game' / 'Data' / 'x.bin'
    plain.write_bytes(b'x')
    assert suite_engine.safe_rel(root, 'game\\Data\\x.bin') == str(plain)
    assert suite_engine.plain_file_in_root(root, str(plain)) is True
    assert suite_engine.plain_file_in_root(root, str(root / 'game' / 'Data')) is False
    assert suite_engine.plain_file_in_root(root, str(tmp_path / 'other')) is False
    for bad in ('..\\escape', 'C:\\evil', '\\rooted', 'a\\..\\b', ''):
        with pytest.raises(SuiteError) as err:
            suite_engine.safe_rel(root, bad)
        assert err.value.code == 'path'
    for rel in ('game\\eboot.bin', 'game\\package.mft', 'game\\sce_sys\\param.sfo',
                'game\\Data\\a.orig', 'game\\Data\\a.ot24-tmp'):
        with pytest.raises(SuiteError) as err:
            suite_engine.safe_rel(root, rel)
        assert 'not a plain file inside the game folder' in str(err.value)
    # Missing file with existing parent is allowed (target to be created); missing folder refused.
    missing_ok = suite_engine.safe_rel(root, 'game\\Data\\new.bin')
    assert missing_ok.endswith('new.bin')
    with pytest.raises(SuiteError):
        suite_engine.safe_rel(root, 'game\\Data\\nodir\\new.bin')

    # A planner returning an unsafe target is refused before snapshot (no backup folder).
    info = _chunk_root(tmp_path, name='root2')
    backups = _backups(tmp_path / 'r2')

    def bad_planner(ctx):
        return {
            'items': [], 'appends': {'game\\eboot.bin': 1}, 'appended': [('game\\eboot.bin', b'x')],
            'toc_writes': {}, 'toc_before': {}, 'toc_bytes': 0,
            'after_state': {'toc_after': [], 'toc_written': [], 'cas_after': []},
            'readback': lambda: None, 'changed': True,
        }

    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(info['root'], str(backups), 'textures', 'n', bad_planner,
                                       oodle=None, **_tx_kw())
    assert 'not a plain file inside the game folder' in str(err.value)
    assert not backups.exists()

    # Symlink target refused when symlinks are available.
    link = root / 'game' / 'Data' / 'link.bin'
    try:
        os.symlink(plain, link)
    except (OSError, NotImplementedError):
        pass
    else:
        with pytest.raises(SuiteError):
            suite_engine.safe_rel(root, 'game\\Data\\link.bin')


class _PlannerPlan:
    """Small helper building a minimal Plan for write_transaction unit checks."""

    def __init__(self, root, toc_rel, toc_path, cas_rel, cas_path, old_toc_bytes, extra=b'XYZ'):
        self.root = pathlib.Path(root)
        self.toc_rel = toc_rel
        self.toc_path = pathlib.Path(toc_path)
        self.cas_rel = cas_rel
        self.cas_path = pathlib.Path(cas_path)
        self.old_toc = old_toc_bytes
        self.extra = extra

    def make(self):
        before_cas = self.cas_path.stat().st_size
        data = fake_gen4b.stored_blocks(b'PAD')
        new_toc = TocFile.load(self.old_toc)
        toc_writes = {self.toc_rel: self.old_toc}
        toc_after = []
        for rel, path in suite_gen4b.list_tocs(self.root):
            if rel == self.toc_rel:
                sha = hashlib.sha256(self.old_toc).hexdigest()
            else:
                sha = hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()
            toc_after.append({'rel': rel, 'sha256': sha})
        cas_after = []
        for rel, path in suite_gen4b.list_cas(self.root):
            length = pathlib.Path(path).stat().st_size
            if rel == self.cas_rel:
                length += len(data)
            cas_after.append({'rel': rel, 'length': length})
        return {
            'items': [{'name': 'x'}],
            'appends': {self.cas_rel: len(data)},
            'appended': [(self.cas_rel, data)],
            'toc_writes': toc_writes,
            'toc_before': {self.toc_rel: hashlib.sha256(self.old_toc).hexdigest()},
            'toc_bytes': sum(pathlib.Path(p).stat().st_size for _r, p in suite_gen4b.list_tocs(self.root)),
            'after_state': {'toc_after': toc_after, 'toc_written': [self.toc_rel], 'cas_after': cas_after},
            'readback': lambda: None,
            'changed': True,
        }


def test_write_transaction_plan_shape_validation(tmp_path):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    # appends mismatch -> invalid plan, no backup folder
    def bad(ctx):
        return {
            'items': [], 'appends': {DATA_CAS_REL: 99}, 'appended': [(DATA_CAS_REL, b'x')],
            'toc_writes': {}, 'toc_before': {}, 'toc_bytes': 0,
            'after_state': {'toc_after': [], 'toc_written': [], 'cas_after': []},
            'readback': lambda: None, 'changed': True,
        }
    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root, str(backups), 'textures', 'n', bad, oodle=None, **_tx_kw())
    assert err.value.code == 'plan' and not backups.exists()

    # toc_before missing a touched TOC -> invalid plan
    def bad2(ctx):
        return {
            'items': [], 'appends': {}, 'appended': [],
            'toc_writes': {DATA_TOC_REL: b'123'}, 'toc_before': {}, 'toc_bytes': 0,
            'after_state': {'toc_after': [{'rel': DATA_TOC_REL, 'sha256': '0' * 64}], 'toc_written': [DATA_TOC_REL],
                            'cas_after': []},
            'readback': lambda: None, 'changed': True,
        }
    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root, str(backups), 'textures', 'n', bad2, oodle=None, **_tx_kw())
    assert err.value.code == 'plan' and not backups.exists()

    # A TOC appearing between plan and snapshot retires the folder and refuses.
    info2 = _chunk_root(tmp_path, name='root2')
    root2 = info2['root']
    backups2 = _backups(tmp_path / 'r2')
    plan = _PlannerPlan(root2, DATA_TOC_REL, info2['toc_path'], DATA_CAS_REL, info2['cas_path'],
                        pathlib.Path(info2['toc_path']).read_bytes()).make()
    orig_snapshot = suite_engine.snapshot

    def snap_add_toc(*a, **k):
        extra_toc = pathlib.Path(info2['toc_path']).parent / 'extra.toc'
        extra_toc.write_bytes(fake_gen4b.toc_bytes())
        return orig_snapshot(*a, **k)

    orig_plan = suite_engine.snapshot
    suite_engine.snapshot = snap_add_toc
    try:
        with pytest.raises(SuiteError) as err:
            suite_engine.write_transaction(root2, str(backups2), 'textures', 'n', lambda ctx: plan,
                                           oodle=None, **_tx_kw())
    finally:
        suite_engine.snapshot = orig_plan
    assert str(err.value) == 'The TOC changed after Overtime read it. Nothing was changed.'
    assert err.value.code == 'toc_changed'
    folder = next(backups2.iterdir())
    assert (folder / RESTORED_MARK).is_file() and not (folder / PENDING_MARK).exists()
    assert suite_engine.read_undo(root2, str(backups2))['entries'] == []


def test_find_backups_256_other_cap_and_always_included(tmp_path):
    info = _chunk_root(tmp_path)
    root = info['root']
    backups = _backups(tmp_path)
    backups.mkdir(parents=True)

    def make_other(folder_name, when):
        folder = backups / folder_name
        folder.mkdir()
        (folder / 'snapshot.json').write_text(json.dumps({
            'schema': 1, 'root': str(root), 'when': when, 'kind': 'textures', 'note': '',
            'mod': None, 'tocs': [], 'cas': [],
        }), encoding='utf-8')
        return folder

    for i in range(300):
        make_other(f'20260101-{i:06d}', float(i))
    # An old orphan folder (pending.txt, no restored.txt) must always be included even beyond 256 others.
    orphan = make_other('19990101-000000', 1.0)
    (orphan / PENDING_MARK).write_text(json.dumps({
        'schema': 1, 'when': 1.0, 'appends': {}, 'toc_written': []}), encoding='utf-8')
    # An undo-referenced old folder must always be included too (not counted against the 256).
    referenced = make_other('19980101-000000', 0.5)
    _write_undo_raw(root, backups, [{
        'dir': str(referenced), 'when': 0.5, 'kind': 'textures', 'note': 'old',
        'toc_after': [], 'toc_written': [], 'cas_after': [],
    }])
    res = suite_engine.find_backups(root, str(backups))
    assert res['problem'] == 'Older backups than the newest 256 are not listed.'
    assert len(res['entries']) == 258     # 256 other + orphan + referenced
    dirs = {os.path.basename(e['dir']) for e in res['entries']}
    assert '19990101-000000' in dirs and '19980101-000000' in dirs
    assert '20260101-000000' not in dirs
    assert any(e['orphan'] for e in res['entries'] if os.path.basename(e['dir']) == '19990101-000000')
    assert any(e['committed'] for e in res['entries'] if os.path.basename(e['dir']) == '19980101-000000')
    # Newest-first ordering by when then folder name
    whens = [e['when'] for e in res['entries']][:5]
    assert whens == sorted(whens, reverse=True)


def test_find_backups_other_cap_orders_by_snapshot_when_then_folder_name(tmp_path):
    info = _chunk_root(tmp_path)
    root = info['root']

    def make(backups_dir, name, when):
        folder = pathlib.Path(backups_dir) / name
        folder.mkdir(parents=True)
        (folder / 'snapshot.json').write_text(json.dumps({
            'schema': 1, 'root': str(root), 'when': when, 'kind': 'textures', 'note': '',
            'mod': None, 'tocs': [], 'cas': [],
        }), encoding='utf-8')
        return folder

    # Lexicographically larger names with older snapshot times must still be hidden by the 256 cap.
    backups = _backups(tmp_path / 'by_when')
    backups.mkdir(parents=True)
    for i in range(256):
        make(backups, f'a{i:04d}', 10000.0 + i)
    for i in range(10):
        make(backups, f'z{i:04d}', float(i))
    res = suite_engine.find_backups(root, str(backups))
    assert res['problem'] == 'Older backups than the newest 256 are not listed.'
    assert len(res['entries']) == 256
    dirs = {os.path.basename(e['dir']) for e in res['entries']}
    assert all(name.startswith('a') for name in dirs)
    assert 'a0000' in dirs and 'z0009' not in dirs

    # Collision suffixes: newer snapshot time wins over lexical order; equal times use folder name.
    backups2 = _backups(tmp_path / 'suffixes')
    backups2.mkdir(parents=True)
    make(backups2, '20260101-000000-2', 50.0)
    make(backups2, '20260101-000000-10', 51.0)
    make(backups2, '20260101-000000-3', 51.0)
    make(backups2, '20260101-000000', 49.0)
    res2 = suite_engine.find_backups(root, str(backups2))
    assert [os.path.basename(e['dir']) for e in res2['entries']] == [
        '20260101-000000-3', '20260101-000000-10', '20260101-000000-2', '20260101-000000']


def test_stage04_sce_sys_exact_path_protected_and_cas_error_wording(tmp_path, monkeypatch):
    assert suite_common.is_protected('game\\sce_sys') is True
    assert suite_common.is_protected('game-UPDATE\\sce_sys') is True
    assert suite_common.is_protected('game\\sce_sys\\param.sfo') is True
    assert suite_common.is_protected('game\\Data\\ok.bin') is False
    # CAS open refusal names the CAS file, not the TOC.
    root = fake_gen4b.build_root(tmp_path / 'casword', update=True, patch_layer=True)
    facts = _ok_facts(root)
    cas = suite_gen4b.list_cas(root)[0][1]
    real_open = open

    def bad_open(path, mode='r', *a, **k):
        if str(path) == str(cas) and 'r+b' in str(mode):
            raise PermissionError('nope')
        return real_open(path, mode, *a, **k)

    import builtins
    monkeypatch.setattr(builtins, 'open', bad_open)
    g = suite_engine.write_gate(root, facts)
    assert not g['ok'] and g['code'] == 'cas_open'
    assert g['message'] == f'The CAS file could not be opened for writing: {cas}'


def test_known_index_skips_the_disk_load_only_when_its_key_matches(tmp_path, monkeypatch):
    info = _chunk_root(tmp_path, raw=b'hello')
    root = str(info['root'])
    backups = _backups(tmp_path)
    cache_dir = str(tmp_path / 'cache')
    held = suite_gen4b.load_or_build_index(root, cache_dir=cache_dir)
    key = suite_gen4b.index_key(root)
    calls = []
    real = suite_gen4b.load_or_build_index
    monkeypatch.setattr(suite_gen4b, 'load_or_build_index',
                        lambda *a, **k: calls.append(1) or real(*a, **k))
    seen = []

    def planner(ctx):
        seen.append(ctx['index'])
        return {'items': [], 'appends': {}, 'appended': [], 'toc_writes': {}, 'toc_before': {},
                'toc_bytes': 0, 'after_state': {'toc_after': [], 'toc_written': [], 'cas_after': []},
                'readback': lambda: None, 'changed': False}

    def go(known):
        return suite_engine.write_transaction(root, str(backups), 'textures', 'n', planner, oodle=None,
                                              cache_dir=cache_dir, known_index=known, **_tx_kw())
    go(lambda r: (held, key))
    assert calls == [] and seen[-1] is held
    go(lambda r: (held, 'stale'))
    assert len(calls) == 1 and seen[-1] is not held
    go(lambda r: 1 / 0)
    assert len(calls) == 2
