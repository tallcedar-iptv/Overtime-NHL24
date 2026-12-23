"""Tests for the US 1.60 update helper (`suite_update`): stock metadata verification, PKG info
and extraction via an injected runner, extracted-folder placement, backup/rollback, game/disk/
process gates and no game/ edits. All trees are synthetic temp fixtures; no real PKG or game data.
"""
import hashlib
import os
import pathlib
import types

import pytest

import fake_gen4b
from overtime_roster.app import suite_update as upd
from overtime_roster.app.suite_common import SuiteError


def _sfo(app_ver='01.60', title='CUSA37933', category='gp'):
    return fake_gen4b._sfo({'TITLE_ID': title, 'APP_VER': app_ver, 'CATEGORY': category})


def _update_folder(base, files, *, app_ver='01.60', title='CUSA37933', category='gp',
                   write_param=True, sfo_bytes=None):
    folder = pathlib.Path(base)
    folder.mkdir(parents=True, exist_ok=True)
    if write_param:
        (folder / 'sce_sys').mkdir(parents=True, exist_ok=True)
        raw = sfo_bytes if sfo_bytes is not None else _sfo(app_ver, title, category)
        (folder / 'sce_sys' / 'param.sfo').write_bytes(raw)
    for rel, data in files.items():
        path = folder / rel.replace('\\', '/')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes(data))
    return folder


def _expect(monkeypatch, files, absent=()):
    patch = []
    add = []
    for rel, data in files.items():
        full = 'game-UPDATE\\' + rel
        patch.append((full, len(data), hashlib.sha256(bytes(data)).hexdigest()))
    for rel in absent:
        add.append('game-UPDATE\\' + rel)
    monkeypatch.setattr(upd, 'PATCH_TARGETS', tuple(patch))
    monkeypatch.setattr(upd, 'ADD_ABSENT_TARGETS', tuple(add))


def _tree_hashes(root):
    out = {}
    base = str(root)
    for top, _dirs, names in os.walk(base):
        for name in names:
            path = os.path.join(top, name)
            rel = os.path.relpath(path, base).replace('\\', '/')
            out[rel] = hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()
    return out


def _huge_disk(_path):
    return types.SimpleNamespace(free=10 * 1024 ** 3)


def _ok_processes():
    return []


def _no_program(_pid):
    return ''


def _ok_kw(**extra):
    kw = dict(processes=_ok_processes, program_path=_no_program, disk_usage=_huge_disk)
    kw.update(extra)
    return kw


# --- metadata constants and verification -----------------------------------------------------------------------------
def test_embedded_update_metadata_constants():
    assert len(upd.UPDATE_TARGETS) == 24
    assert len(upd.PATCH_TARGETS) == 21
    assert len(upd.ADD_ABSENT_TARGETS) == 3
    patches = [x for x in upd.UPDATE_TARGETS if x['action'] == 'patch']
    adds = [x for x in upd.UPDATE_TARGETS if x['action'] == 'add']
    assert len(patches) == 21 and len(adds) == 3
    for item in patches:
        assert item['path'].startswith('game-UPDATE\\Patch\\Gen4b\\')
        assert item['stock_size'] > 0
        assert len(item['stock_sha256']) == 64
        int(item['stock_sha256'], 16)
    assert {os.path.basename(p) for p in upd.ADD_ABSENT_TARGETS} == {'cas_05.cas', 'cas_13.cas', 'cas_14.cas'}
    assert upd.UPDATE_VERSION == '01.60' and upd.TITLE_ID == 'CUSA37933'
    assert upd.UPDATE_FREE_BYTES == 6 * 1024 ** 3


def test_verify_update_folder_success_and_refusals(tmp_path, monkeypatch):
    files = {'Patch\\Gen4b\\a.bin': b'ALPHA', 'Patch\\Gen4b\\sub\\b.bin': b'BETA'}
    _expect(monkeypatch, files, absent=['Patch\\Gen4b\\new.bin'])
    good = _update_folder(tmp_path / 'game-UPDATE', files)
    res = upd.verify_update_folder(good)
    assert res['ok'] and res['problem'] == ''
    assert res['app_ver'] == '01.60' and res['title_id'] == 'CUSA37933'
    assert res['patch'] == 2 and res['add'] == 1 and res['checked'] == 3

    # Wrong version / title / no param.sfo.
    wrong_ver = _update_folder(tmp_path / 'wrong_ver' / 'game-UPDATE', files, app_ver='01.61')
    r = upd.verify_update_folder(wrong_ver)
    assert not r['ok'] and r['problem'] == upd.MSG_WRONG_VERSION_FOLDER.format(version='01.61')
    wrong_title = _update_folder(tmp_path / 'wrong_title' / 'game-UPDATE', files, title='CUSA37934')
    assert not upd.verify_update_folder(wrong_title)['ok']
    assert upd.verify_update_folder(wrong_title)['problem'] == upd.MSG_WRONG_TITLE_FOLDER
    no_param = _update_folder(tmp_path / 'no_param', files, write_param=False)
    assert upd.verify_update_folder(no_param)['problem'] == upd.MSG_NO_PARAM_FOLDER
    bad_param = _update_folder(tmp_path / 'bad_param', files, sfo_bytes=b'not an sfo')
    assert not upd.verify_update_folder(bad_param)['ok']
    wrong_cat = _update_folder(tmp_path / 'wrong_cat' / 'game-UPDATE', files, category='gd')
    assert upd.verify_update_folder(wrong_cat)['problem'] == upd.MSG_WRONG_CATEGORY
    missing_dir = tmp_path / 'does-not-exist'
    assert upd.verify_update_folder(missing_dir)['problem'] == upd.MSG_BAD_FOLDER

    # Missing / wrong size / wrong hash target.
    missing = _update_folder(tmp_path / 'missing' / 'game-UPDATE',
                             {'Patch\\Gen4b\\b.bin': b'BETA'})
    r = upd.verify_update_folder(missing)
    assert r['problem'] == upd.MSG_MISSING_TARGET.format(path='Patch\\Gen4b\\a.bin')
    wrong_size = _update_folder(tmp_path / 'wrong_size' / 'game-UPDATE',
                                {'Patch\\Gen4b\\a.bin': b'ALPHAX', 'Patch\\Gen4b\\sub\\b.bin': b'BETA'})
    assert upd.verify_update_folder(wrong_size)['problem'] == upd.MSG_WRONG_SIZE.format(path='Patch\\Gen4b\\a.bin')
    wrong_hash = _update_folder(tmp_path / 'wrong_hash' / 'game-UPDATE',
                                {'Patch\\Gen4b\\a.bin': b'ALPHB', 'Patch\\Gen4b\\sub\\b.bin': b'BETA'})
    assert upd.verify_update_folder(wrong_hash)['problem'] == upd.MSG_BAD_HASH.format(path='Patch\\Gen4b\\a.bin')
    add_present = _update_folder(tmp_path / 'add_present' / 'game-UPDATE',
                                 {'Patch\\Gen4b\\a.bin': b'ALPHA', 'Patch\\Gen4b\\sub\\b.bin': b'BETA',
                                  'Patch\\Gen4b\\new.bin': b'SHOULD NOT BE HERE'})
    assert upd.verify_update_folder(add_present)['problem'] == upd.MSG_ADD_PRESENT.format(path='Patch\\Gen4b\\new.bin')

    # Injectable inspector and expected files.
    injected = _update_folder(tmp_path / 'injected' / 'game-UPDATE', {'Patch\\x.bin': b'XYZ'})
    explicit = upd.verify_update_folder(
        injected,
        inspector=lambda folder: {'title_id': 'CUSA37933', 'app_ver': '01.60', 'category': 'gp'},
        expected_patch=(('game-UPDATE\\Patch\\x.bin', 3, hashlib.sha256(b'XYZ').hexdigest()),),
        expected_add=(),
    )
    assert explicit['ok'] and explicit['checked'] == 1
    bad_inspector = upd.verify_update_folder(
        injected, inspector=lambda folder: {'ok': False, 'problem': 'custom problem'},
        expected_patch=(), expected_add=())
    assert not bad_inspector['ok'] and bad_inspector['problem'] == 'custom problem'


# --- PKG info parsing and validation ----------------------------------------------------------------------------------
def _pkg_line(**overrides):
    values = dict(content_id='UP0006-CUSA37933_00-NHLPS4HOCKEY2024', title_id='CUSA37933',
                  category='gp', kind='patch', app_ver='01.60', version='01.00',
                  flags='fake', size='5845155840', title='NHL 24')
    values.update(overrides)
    return ('pkg: content_id={content_id} title_id={title_id} category={category} kind={kind} '
            'app_ver={app_ver} version={version} flags="{flags}" size={size} title="{title}"').format(**values)


def _dummy_files(tmp_path):
    pkg = tmp_path / 'NHL.24.Update.v1.60-CUSA37933.pkg'
    pkg.write_bytes(b'FAKE PKG PLACEHOLDER')
    exe = tmp_path / 'emulator' / 'dist' / 'nhl24.exe'
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b'MZ dummy')
    return pkg, exe


def test_pkg_info_accept_json_plain_and_refusals(tmp_path):
    pkg, exe = _dummy_files(tmp_path)
    root = tmp_path / 'root'
    calls = []

    def good_runner(argv, cwd=None, on_line=None):
        calls.append(list(argv))
        return {'returncode': 0, 'stdout': _pkg_line() + '\ntarget: ' + os.path.join(str(root), 'game-UPDATE')
                + '\ndone\n', 'stderr': ''}

    info = upd.read_pkg_info(pkg, root, runner=good_runner, emulator=str(exe))
    assert info['title_id'] == 'CUSA37933' and info['kind'] == 'patch' and info['app_ver'] == '01.60'
    assert info['category'] == 'gp' and info['title'] == 'NHL 24'
    argv = calls[0]
    assert argv[:2] == [str(exe), '--extract-pkg']
    assert argv[2] == str(pkg)
    assert argv[argv.index('--extract-to') + 1] == os.path.join(str(root), 'game')
    assert argv[-1] == '--pkg-info'

    # JSON output is accepted too.
    def json_runner(argv, cwd=None, on_line=None):
        return {'returncode': 0, 'stdout': '{"title_id":"CUSA37933","kind":"patch","app_ver":"01.60",'
                                            '"category":"gp","content_id":"X"}', 'stderr': ''}

    j = upd.read_pkg_info(pkg, root, runner=json_runner, emulator=str(exe))
    assert j['title_id'] == 'CUSA37933' and j['kind'] == 'patch' and j['app_ver'] == '01.60'

    # Wrong title / kind / version.
    for line, code, msg in [
        (_pkg_line(title_id='CUSA37934'), 'pkg_title', upd.MSG_WRONG_TITLE),
        (_pkg_line(kind='base', category='gd'), 'pkg_kind', upd.MSG_WRONG_KIND),
        (_pkg_line(app_ver='01.61'), 'pkg_version', upd.MSG_WRONG_APPVER.format(version='01.61')),
    ]:
        def bad_runner(argv, cwd=None, on_line=None, _line=line):
            return {'returncode': 0, 'stdout': _line + '\ndone\n', 'stderr': ''}
        with pytest.raises(SuiteError) as err:
            upd.read_pkg_info(pkg, root, runner=bad_runner, emulator=str(exe))
        assert str(err.value) == msg and err.value.code == code

    # Missing fields and extractor error line.
    def empty_runner(argv, cwd=None, on_line=None):
        return {'returncode': 0, 'stdout': 'done\n', 'stderr': ''}
    with pytest.raises(SuiteError) as err:
        upd.read_pkg_info(pkg, root, runner=empty_runner, emulator=str(exe))
    assert str(err.value) == upd.MSG_BAD_INFO

    def error_runner(argv, cwd=None, on_line=None):
        return {'returncode': 1, 'stdout': 'error: only the base game can be installed\n', 'stderr': ''}
    with pytest.raises(SuiteError) as err:
        upd.read_pkg_info(pkg, root, runner=error_runner, emulator=str(exe))
    assert str(err.value) == upd.MSG_PKG_READ_FAILED.format(reason='only the base game can be installed')

    # Retail Sony package decrypt failure gets the plain fake-signed message.
    def decrypt_runner(argv, cwd=None, on_line=None):
        return {'returncode': 1, 'stdout': 'error: Failed to decrypt the PFS key (not a fake-signed package?)\n',
                'stderr': ''}
    with pytest.raises(SuiteError) as err:
        upd.read_pkg_info(pkg, root, runner=decrypt_runner, emulator=str(exe))
    assert str(err.value) == upd.MSG_DECRYPT and err.value.code == 'decrypt'
    assert 'retail Sony update package' in str(err.value) and 'fake-signed' in str(err.value)


# --- fake runner PKG install, backup and rollback ---------------------------------------------------------------------
def test_install_from_pkg_fake_runner_success_backup_and_rollback(tmp_path, monkeypatch):
    files = {'Patch\\Gen4b\\new.bin': b'NEW-UPDATE-DATA'}
    _expect(monkeypatch, files, absent=['Patch\\Gen4b\\new-add.bin'])
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    old_update = root / 'game-UPDATE'
    (old_update / 'old-marker.txt').write_bytes(b'old update marker')
    game_before = _tree_hashes(root / 'game')
    pkg, exe = _dummy_files(tmp_path)
    pkg_before = pkg.read_bytes()
    calls = []

    def runner(argv, cwd=None, on_line=None):
        calls.append(list(argv))
        if '--pkg-info' in argv:
            return {'returncode': 0, 'stdout': _pkg_line() + '\ndone\n', 'stderr': ''}
        extract_to = argv[argv.index('--extract-to') + 1]
        staged = pathlib.Path(extract_to + '-UPDATE')
        (staged / 'sce_sys').mkdir(parents=True, exist_ok=True)
        (staged / 'sce_sys' / 'param.sfo').write_bytes(_sfo())
        for rel, data in files.items():
            path = staged / rel.replace('\\', '/')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bytes(data))
        (staged / 'Patch' / 'Gen4b' / 'extra.txt').write_bytes(b'extra')
        if on_line:
            on_line('done')
        return {'returncode': 0, 'stdout': 'done\n', 'stderr': ''}

    res = upd.install_from_pkg(str(pkg), str(root), runner=runner, emulator=str(exe),
                               **_ok_kw())
    assert res['installed'] and not res['already'] and res['replaced']
    assert len(calls) == 2
    assert '--pkg-info' in calls[0] and calls[0][calls[0].index('--extract-to') + 1] == os.path.join(str(root), 'game')
    staging_extract = calls[1][calls[1].index('--extract-to') + 1]
    assert staging_extract != os.path.join(str(root), 'game')
    assert os.path.dirname(os.path.dirname(staging_extract)).startswith(str(root))
    assert not list(root.glob('.ot24-update-*'))
    assert (root / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'new.bin').read_bytes() == b'NEW-UPDATE-DATA'
    assert (root / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'extra.txt').read_bytes() == b'extra'
    assert not (root / 'game-UPDATE' / 'old-marker.txt').exists()
    assert (pathlib.Path(res['backup']) / 'old-marker.txt').read_bytes() == b'old update marker'
    assert _tree_hashes(root / 'game') == game_before
    assert pkg.read_bytes() == pkg_before
    assert not list(root.glob('game-UPDATE.ot24-new-*'))

    rb = upd.rollback_update(str(root), res['backup'], processes=_ok_processes,
                             program_path=_no_program)
    assert rb['ok'] and rb['restored']
    assert (root / 'game-UPDATE' / 'old-marker.txt').read_bytes() == b'old update marker'
    assert not (root / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'new.bin').exists()
    assert not os.path.exists(res['backup'])
    assert _tree_hashes(root / 'game') == game_before

    # Rollback without a backup removes game-UPDATE entirely.
    rb2 = upd.rollback_update(str(root), '', processes=_ok_processes, program_path=_no_program)
    assert rb2['ok'] and not rb2['restored'] and rb2['removed']
    assert not (root / 'game-UPDATE').exists()
    assert _tree_hashes(root / 'game') == game_before


def test_install_from_pkg_decrypt_failure_leaves_root_untouched(tmp_path, monkeypatch):
    _expect(monkeypatch, {'Patch\\Gen4b\\a.bin': b'A'})
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    old = _tree_hashes(root / 'game-UPDATE')
    game_before = _tree_hashes(root / 'game')
    pkg, exe = _dummy_files(tmp_path)

    def runner(argv, cwd=None, on_line=None):
        return {'returncode': 1, 'stdout': 'error: Failed to decrypt the PFS key (not a fake-signed package?)\n',
                'stderr': ''}

    with pytest.raises(SuiteError) as err:
        upd.install_from_pkg(str(pkg), str(root), runner=runner, emulator=str(exe), **_ok_kw())
    assert str(err.value) == upd.MSG_DECRYPT
    assert _tree_hashes(root / 'game-UPDATE') == old
    assert _tree_hashes(root / 'game') == game_before
    assert not list(root.glob('.ot24-update-*'))


# --- extracted folder placement, source untouched, already-installed ---------------------------------------------------
def test_install_from_folder_places_copy_and_leaves_source_untouched(tmp_path, monkeypatch):
    files = {'Patch\\Gen4b\\a.bin': b'FRESH-A', 'Patch\\Gen4b\\sub\\b.bin': b'FRESH-B'}
    _expect(monkeypatch, files, absent=['Patch\\Gen4b\\new.bin'])
    root = fake_gen4b.build_root(tmp_path / 'root', update=False, patch_layer=False)
    assert not (root / 'game-UPDATE').exists()
    game_before = _tree_hashes(root / 'game')
    source = _update_folder(tmp_path / 'downloads' / 'game-UPDATE', files)
    source_before = _tree_hashes(source)

    res = upd.install_from_folder(str(source), str(root), **_ok_kw(progress=lambda *a: None))
    assert res['installed'] and not res['replaced'] and res['backup'] == ''
    assert res['files'] == 3
    target = root / 'game-UPDATE'
    assert (target / 'Patch' / 'Gen4b' / 'a.bin').read_bytes() == b'FRESH-A'
    assert (target / 'sce_sys' / 'param.sfo').read_bytes() == _sfo()
    assert _tree_hashes(source) == source_before          # raw user files untouched
    assert source.is_dir()
    assert _tree_hashes(root / 'game') == game_before
    assert not list(root.glob('game-UPDATE.ot24-new-*'))

    # Parent folder containing game-UPDATE is also accepted.
    root2 = fake_gen4b.build_root(tmp_path / 'root2', update=False, patch_layer=False)
    res2 = upd.install_update(str(tmp_path / 'downloads'), str(root2), **_ok_kw())
    assert res2['installed']
    assert (root2 / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'a.bin').read_bytes() == b'FRESH-A'

    # Already installed at the target is a verified no-op.
    res3 = upd.place_update_folder(str(root / 'game-UPDATE'), str(root), **_ok_kw())
    assert res3['installed'] and res3['already'] and not res3['replaced']
    assert _tree_hashes(source) == source_before


# --- gates: running game, disk, root shape, missing input, no S:, swap rollback ----------------------------------------
def test_install_gates_and_swap_failure_rollback(tmp_path, monkeypatch):
    files = {'Patch\\Gen4b\\a.bin': b'DATA'}
    _expect(monkeypatch, files, absent=['Patch\\Gen4b\\add.bin'])
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    (root / 'game-UPDATE' / 'old-marker.txt').write_bytes(b'old')
    source = _update_folder(tmp_path / 'src' / 'game-UPDATE', files)
    game_before = _tree_hashes(root / 'game')
    old_before = _tree_hashes(root / 'game-UPDATE')

    # Game running refuses before creating anything.
    kw = _ok_kw(processes=lambda: [(1234, 'nhl24.exe')], program_path=_no_program)
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(root), **kw)
    assert str(err.value) == 'NHL 24 is running. Close it first, then try again.'
    assert _tree_hashes(root / 'game-UPDATE') == old_before
    assert not list(root.glob('game-UPDATE.ot24-new-*')) and not list(root.glob('.ot24-update-*'))

    # Processes unavailable (OSError) also refuses.
    def broken_processes():
        raise OSError('no process list')
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(root),
                                **_ok_kw(processes=broken_processes, program_path=_no_program))
    assert str(err.value) == 'Windows does not say which programs run, so the game files were not touched. Try again.'

    # Not enough free disk refuses.
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(root),
                                **_ok_kw(disk_usage=lambda p: types.SimpleNamespace(free=100)))
    assert 'Not enough disk space' in str(err.value)
    assert '6.0 GB' in str(err.value)

    # Bad root and missing input / S: drive guard.
    empty = tmp_path / 'empty-root'
    empty.mkdir()
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(empty), **_ok_kw())
    assert str(err.value) == upd.MSG_BAD_ROOT
    with pytest.raises(SuiteError) as err:
        upd.install_update(str(tmp_path / 'missing.pkg'), str(root), **_ok_kw())
    assert str(err.value) == upd.MSG_NO_INPUT
    with pytest.raises(SuiteError) as err:
        upd.install_update('S:/NHL24/update.pkg', str(root), **_ok_kw())
    assert str(err.value) == upd.MSG_S_DRIVE and err.value.code == 's_drive'
    with pytest.raises(SuiteError) as err:
        upd.place_update_folder('S:/NHL24/game-UPDATE', str(root), **_ok_kw())
    assert str(err.value) == upd.MSG_S_DRIVE
    assert upd.find_update_sources('S:/NHL24/update.pkg', dirs=[], env={}) == []
    assert _tree_hashes(root / 'game-UPDATE') == old_before

    # Copy failure leaves the old update and game/ untouched.
    real_copytree = upd.shutil.copytree
    monkeypatch.setattr(upd.shutil, 'copytree',
                        lambda *a, **k: (_ for _ in ()).throw(OSError('copy blew up')))
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(root), **_ok_kw())
    assert 'copied into place' in str(err.value) and 'Nothing was changed' in str(err.value)
    assert _tree_hashes(root / 'game-UPDATE') == old_before
    assert not list(root.glob('game-UPDATE.ot24-new-*'))
    monkeypatch.setattr(upd.shutil, 'copytree', real_copytree)

    # Swap failure restores the backup and removes the temp copy.
    real_rename = os.rename
    state = {'failed': False}

    def flaky_rename(src, dst):
        if not state['failed'] and os.path.basename(src).startswith('game-UPDATE.ot24-new-'):
            state['failed'] = True
            raise OSError('rename blew up')
        return real_rename(src, dst)

    monkeypatch.setattr(upd.os, 'rename', flaky_rename)
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(root), **_ok_kw())
    assert str(err.value) == upd.MSG_SWAP_FAILED
    assert state['failed']
    assert _tree_hashes(root / 'game-UPDATE') == old_before
    assert _tree_hashes(root / 'game') == game_before
    assert not list(root.glob('game-UPDATE.ot24-new-*'))
    assert not list(root.glob('game-UPDATE.ot24-backup-*'))
    monkeypatch.setattr(upd.os, 'rename', real_rename)


def test_find_emulator_and_update_sources(tmp_path, monkeypatch):
    # find_emulator from explicit, env and fixed folder candidates.
    emu = tmp_path / 'custom' / 'emulator' / 'dist' / 'nhl24.exe'
    emu.parent.mkdir(parents=True, exist_ok=True)
    emu.write_bytes(b'MZ')
    assert upd.find_emulator(str(emu), dirs=[], env={}) == str(emu)
    assert upd.find_emulator(str(tmp_path / 'custom'), dirs=[], env={}) == str(emu)
    app = tmp_path / 'appdir'
    (app / 'emulator' / 'dist').mkdir(parents=True, exist_ok=True)
    (app / 'emulator' / 'dist' / 'nhl24.exe').write_bytes(b'MZ')
    assert upd.find_emulator(None, dirs=[str(app)], env={}) == os.path.join(str(app), 'emulator', 'dist', 'nhl24.exe')
    assert upd.find_emulator(None, dirs=[str(tmp_path / 'nothing')], env={}) == ''
    assert upd.find_emulator(str(tmp_path / 'nothing'), dirs=[], env={}) == ''
    with pytest.raises(SuiteError) as err:
        upd.install_from_pkg(str(tmp_path / 'x.pkg'), str(tmp_path), runner=lambda *a, **k: {},
                             emulator=str(tmp_path / 'no-emulator'))
    # root check comes first; use a valid root to reach the emulator check
    root = fake_gen4b.build_root(tmp_path / 'root-emu', update=True, patch_layer=True)
    pkg = tmp_path / 'x.pkg'
    pkg.write_bytes(b'x')
    with monkeypatch.context() as m:
        m.setattr(upd, 'find_emulator', lambda *a, **k: '')
        with pytest.raises(SuiteError) as err:
            upd.install_from_pkg(str(pkg), str(root), runner=lambda *a, **k: {},
                                 emulator=str(tmp_path / 'no-emulator'), **_ok_kw())
    assert str(err.value) == upd.MSG_NO_EMULATOR

    # Update source discovery: explicit, updates folder, extracted game-UPDATE.
    materials = tmp_path / 'Centre Ice Mods'
    materials.mkdir()
    pkg_file = materials / 'NHL.24.Update.v1.60-CUSA37933.pkg'
    pkg_file.write_bytes(b'pkg')
    extracted = materials / 'game-UPDATE'
    extracted.mkdir()
    (extracted / 'sce_sys').mkdir()
    (extracted / 'sce_sys' / 'param.sfo').write_bytes(_sfo())
    found = upd.find_update_sources(dirs=[str(materials)], env={})
    assert str(pkg_file) in found and str(extracted) in found
    assert upd.find_update_sources(str(pkg_file), dirs=[], env={}) == [str(pkg_file)]
    assert upd.find_update_source(dirs=[str(materials)], env={}) == str(pkg_file)
    updates = tmp_path / 'app' / 'updates'
    updates.mkdir(parents=True)
    pkg2 = updates / 'update.pkg'
    pkg2.write_bytes(b'pkg2')
    assert upd.find_update_sources(dirs=[str(updates)], env={}) == [str(pkg2)]
    empty_dir = tmp_path / 'empty-src'
    empty_dir.mkdir()
    assert upd.find_update_sources(dirs=[str(empty_dir)], env={}) == []
    assert upd.find_update_source(dirs=[str(empty_dir)], env={}) == ''


def test_find_update_backups_finds_only_plain_backup_dirs_under_root(tmp_path):
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    root_abs = os.path.abspath(str(root))
    old = pathlib.Path(root_abs) / 'game-UPDATE.ot24-backup-older'
    new = pathlib.Path(root_abs) / 'game-UPDATE.ot24-backup-newer'
    old.mkdir()
    (old / 'marker.txt').write_bytes(b'old')
    new.mkdir()
    (new / 'marker.txt').write_bytes(b'new')
    os.utime(old, (1000, 1000))
    os.utime(new, (2000, 2000))
    other = pathlib.Path(root_abs) / 'not-a-backup.ot24-backup-x'
    other.mkdir()
    outside = tmp_path / 'game-UPDATE.ot24-backup-outside'
    outside.mkdir()
    assert upd.find_update_backups(root_abs) == [str(new), str(old)]
    assert upd.is_update_backup(str(new), root_abs) is True
    assert upd.is_update_backup(str(old), root_abs) is True
    assert upd.is_update_backup(str(other), root_abs) is False
    assert upd.is_update_backup(str(outside), root_abs) is False
    assert upd.is_update_backup(str(tmp_path / 'missing'), root_abs) is False
    assert upd.find_update_backups(tmp_path / 'no-root') == []
    # S: is refused without probing it.
    assert upd.find_update_backups('S:/NHL24') == []
    assert upd.is_update_backup('S:/NHL24/game-UPDATE.ot24-backup-x', 'S:/NHL24') is False


def test_module_has_no_network_or_s_drive_code():
    import inspect
    source = inspect.getsource(upd)
    for forbidden in ('import socket', 'import urllib', 'import requests', 'urlopen', 'http.client'):
        assert forbidden not in source
    assert "'S:\\\\" not in source and '"S:/' not in source


# --- stage 04 fixes: update write gates, rollback containment, orphan staging, restore messages --------------------
def test_install_and_rollback_refuse_eu_unknown_blocked_roots_and_foreign_backups(tmp_path, monkeypatch):
    files = {'Patch\\Gen4b\\a.bin': b'DATA'}
    _expect(monkeypatch, files, absent=[])
    source = _update_folder(tmp_path / 'gate-src' / 'game-UPDATE', files)

    # EU root is refused before any copy, even though install_from_pkg/folder would otherwise succeed.
    eu = fake_gen4b.build_root(tmp_path / 'gate-eu', update=True, patch_layer=True, eu=True)
    before = _tree_hashes(eu)
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(eu), **_ok_kw())
    assert str(err.value) == upd.suite_engine.MSG_EU and err.value.code == 'eu'
    assert _tree_hashes(eu) == before

    # Unknown title is refused.
    unknown = fake_gen4b.build_root(tmp_path / 'gate-unknown', update=True, patch_layer=True)
    (unknown / 'game' / 'sce_sys' / 'param.sfo').write_bytes(_sfo('01.00', 'CUSA99999'))
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(unknown), **_ok_kw())
    assert err.value.code == 'unknown-version'

    # Wrong base version is refused.
    wrong_base = fake_gen4b.build_root(tmp_path / 'gate-base', update=True, patch_layer=True, version='01.60')
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(wrong_base), **_ok_kw())
    assert err.value.code == 'wrong-base'

    # Centre Ice's own backup state and <root>-mods block the swap.
    root = fake_gen4b.build_root(tmp_path / 'gate-blocked', update=True, patch_layer=True)
    ci_state = root / 'user' / 'cims_mod_backup' / 'state.json'
    ci_state.parent.mkdir(parents=True)
    ci_state.write_bytes(b'{}')
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(root), **_ok_kw())
    assert err.value.code == 'centre_ice_backup'
    ci_state.unlink()

    # An installed parent Mods package no longer blocks the update helper: Suite writes layer over the mod.
    monkeypatch.setattr(upd.suite_engine, 'mods_installed_problem',
                        lambda rootarg=None, backups_dir=None: upd.suite_engine.MSG_MODS_INSTALLED)
    facts = upd.suite_engine.game_facts(str(root))
    facts.update({'mods_installed': True, 'mods_state': 'installed',
                  'mods_note': upd.suite_engine.MSG_MODS_LAYERED})
    gate = upd.suite_engine.update_write_gate_fast(str(root), facts)
    assert gate['ok'] is True
    ok_layered = upd.install_from_folder(str(source), str(root), **_ok_kw())
    assert ok_layered['installed']
    assert (root / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'a.bin').read_bytes() == b'DATA'
    monkeypatch.setattr(upd.suite_engine, 'mods_installed_problem', lambda rootarg=None, backups_dir=None: '')

    (pathlib.Path(str(root) + '-mods')).mkdir()
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(root), **_ok_kw())
    assert err.value.code == 'mods_dir'
    shutil_rm = pathlib.Path(str(root) + '-mods')
    shutil_rm.rmdir()

    # A US 01.00 base-only root is allowed by the update gate (the helper installs the first game-UPDATE).
    base_only = fake_gen4b.build_root(tmp_path / 'gate-base-only', update=False, patch_layer=False)
    ok = upd.install_from_folder(str(source), str(base_only), **_ok_kw())
    assert ok['installed'] and (base_only / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'a.bin').read_bytes() == b'DATA'
    # Rollback on an EU root is also refused (never deletes/replaces game-UPDATE there).
    eu_target = eu / 'game-UPDATE'
    keep = _tree_hashes(eu_target)
    with pytest.raises(SuiteError) as err:
        upd.rollback_update(str(eu), '', processes=_ok_processes, program_path=_no_program)
    assert str(err.value) == upd.suite_engine.MSG_EU
    assert _tree_hashes(eu_target) == keep


def test_rollback_rejects_foreign_and_cross_root_backup_directories(tmp_path):
    files = {'Patch\\Gen4b\\a.bin': b'DATA'}
    root_a = fake_gen4b.build_root(tmp_path / 'rba', update=True, patch_layer=True)
    root_b = fake_gen4b.build_root(tmp_path / 'rbb', update=True, patch_layer=True)
    (root_a / 'game-UPDATE' / 'A.txt').write_bytes(b'A-UPDATE')
    (root_b / 'game-UPDATE' / 'B.txt').write_bytes(b'B-UPDATE')
    outside = tmp_path / 'precious-outside'
    outside.mkdir()
    (outside / 'keep.txt').write_bytes(b'PRECIOUS')
    backup_a = root_a / 'game-UPDATE.ot24-backup-token'
    backup_a.mkdir()
    (backup_a / 'old.txt').write_bytes(b'OLD-A')
    b_before = _tree_hashes(root_b / 'game-UPDATE')

    with pytest.raises(SuiteError) as err:
        upd.rollback_update(str(root_b), str(outside), processes=_ok_processes, program_path=_no_program)
    assert str(err.value) == upd.MSG_BACKUP_BAD.format(path=str(outside))
    assert (outside / 'keep.txt').read_bytes() == b'PRECIOUS'
    assert _tree_hashes(root_b / 'game-UPDATE') == b_before

    with pytest.raises(SuiteError) as err:
        upd.rollback_update(str(root_b), str(backup_a), processes=_ok_processes, program_path=_no_program)
    assert str(err.value) == upd.MSG_BACKUP_BAD.format(path=str(backup_a))
    assert backup_a.is_dir() and (backup_a / 'old.txt').read_bytes() == b'OLD-A'
    assert _tree_hashes(root_b / 'game-UPDATE') == b_before
    # The valid backup still restores on its own root.
    res = upd.rollback_update(str(root_a), str(backup_a), processes=_ok_processes, program_path=_no_program)
    assert res['restored'] and (root_a / 'game-UPDATE' / 'old.txt').read_bytes() == b'OLD-A'


def test_install_cleans_orphan_staging_and_surfaces_backup_on_failed_restore(tmp_path, monkeypatch):
    files = {'Patch\\Gen4b\\a.bin': b'DATA'}
    _expect(monkeypatch, files, absent=[])
    root = fake_gen4b.build_root(tmp_path / 'orphan-root', update=True, patch_layer=True)
    (root / 'game-UPDATE' / 'old.txt').write_bytes(b'OLD')
    orphan = root / '.ot24-update-oldcrash'
    orphan.mkdir()
    (orphan / 'leftover.bin').write_bytes(b'X')
    pkg, exe = _dummy_files(tmp_path)

    def decrypt_fail(argv, cwd=None, on_line=None):
        return {'returncode': 1, 'stdout': 'error: Failed to decrypt the PFS key (not a fake-signed package?)\n',
                'stderr': ''}

    with pytest.raises(SuiteError) as err:
        upd.install_from_pkg(str(pkg), str(root), runner=decrypt_fail, emulator=str(exe), **_ok_kw())
    assert str(err.value) == upd.MSG_DECRYPT
    assert not orphan.exists()

    # If the swap fails and restoring the old folder also fails, the error names the kept backup.
    source = _update_folder(tmp_path / 'swap-src' / 'game-UPDATE', files)
    old_before = _tree_hashes(root / 'game-UPDATE')
    real_rename = os.rename

    def bad_rename(src, dst):
        base = os.path.basename(src)
        if base.startswith('game-UPDATE.ot24-new-') or base.startswith('game-UPDATE.ot24-backup-'):
            raise OSError('rename refused')
        return real_rename(src, dst)

    monkeypatch.setattr(upd.os, 'rename', bad_rename)
    with pytest.raises(SuiteError) as err:
        upd.install_from_folder(str(source), str(root), **_ok_kw())
    msg = str(err.value)
    assert 'kept at' in msg and 'game-UPDATE.ot24-backup-' in msg
    backups = list(root.glob('game-UPDATE.ot24-backup-*'))
    assert backups and (backups[0] / 'old.txt').read_bytes() == b'OLD'
    assert not (root / 'game-UPDATE').exists()
