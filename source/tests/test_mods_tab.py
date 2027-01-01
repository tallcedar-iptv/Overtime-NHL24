"""ModsCtl through the real Controller/Api on synthetic packages and temp fake builds (no live S:/, no network)."""
import builtins
import copy
import hashlib
import json
import os
import pathlib
import shutil
import socket
import threading
import time

import pytest

import fake_mods
from overtime_roster.app import mods_ctl, mods_engine, mods_pkg, patch_ctl, paths, procs
from overtime_roster.window import main as app_main

GI = 1 << 30
FILES = [
    {'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch',
     'stock_bytes': b'0123456789' * 20, 'mod_bytes': b'0123456789' + b'XXXX' + b'23456789' * 19 + b'TAIL'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\new.bin', 'action': 'add', 'mod_bytes': b'brand new file'},
    {'path': 'game\\Data\\Gen4b\\b.bin', 'action': 'patch',
     'stock_bytes': b'B' * 40, 'mod_bytes': b'C' * 40},
]


class Usage:
    def __init__(self, free):
        self.free = free
        self.total = free
        self.used = 0


def make_build_root(tmp_path, update='01.60', name='NHL24-PC-v1.0.2'):
    root = pathlib.Path(tmp_path) / name
    fake_mods.make_game(root, update=update)
    (root / 'nhl24.exe').write_bytes(b'MZ')
    (root / 'bbport_dlss.dll').write_bytes(b'MZ')
    tex = root / 'user' / 'texture_override'
    tex.mkdir(parents=True, exist_ok=True)
    (tex / 'placeholder.dds').write_bytes(b'dds')
    return root


def setup_env(tmp_path, monkeypatch, update='01.60', files=None, package_name='m.cimspkg'):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))
    root = make_build_root(tmp_path, update=update)
    monkeypatch.setenv('OT24_HILALS_ROOT', str(root))
    monkeypatch.setenv('OT24_HAJDEO_ROOT', str(pathlib.Path(tmp_path) / 'none-hajdeo'))
    monkeypatch.setenv('OT24_VRAM_ROOT', str(pathlib.Path(tmp_path) / 'none-vram'))
    p = pathlib.Path(fake_mods.make_package(pathlib.Path(tmp_path) / package_name, files if files is not None else FILES))
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    fake_mods.set_stock(root, p)
    return root, p, pkg, snap


@pytest.fixture
def app(tmp_path, monkeypatch):
    root, p, pkg, snap = setup_env(tmp_path, monkeypatch)
    host, ctl, api = app_main.build(reopen=False)
    return {'root': root, 'p': p, 'pkg': pkg, 'snap': snap, 'host': host, 'ctl': ctl, 'api': api,
            'tmp': tmp_path}


from jobwait import settle  # noqa: E402,F401  (waits for the job threads, not only for busy)


def view(ctl, name='mods'):
    return ctl.host.sources[name]()


def run(ctl, fn, *args):
    reply = fn(*args)
    settle(ctl)
    return reply


def ask_answer(ctl, api, question_id, answer):
    reply = api.answer(question_id, answer)
    settle(ctl)
    return reply


def do_check(a):
    return run(a['ctl'], a['api'].mods_check)


def do_import(a, path=None):
    return a['api'].mods_import(str(path or a['p']))


def do_apply_ask(a):
    reply = a['api'].mods_apply()
    assert 'asked' in reply, reply
    return reply['asked']


def do_apply(a):
    ident = do_apply_ask(a)
    ask_answer(a['ctl'], a['api'], ident, 'install')
    return view(a['ctl'])['item']['status']


def do_revert_ask(a):
    reply = a['api'].mods_revert()
    assert 'asked' in reply, reply
    return reply['asked']


def do_revert(a):
    ident = do_revert_ask(a)
    ask_answer(a['ctl'], a['api'], ident, 'revert')


def test_mods_pick_browser_cancel_path(app, monkeypatch):
    host, ctl, api, p = app['host'], app['ctl'], app['api'], app['p']
    picks = []
    answers = [None, '', str(p)]
    monkeypatch.setattr(host, 'pick', lambda folder, start='', kinds=(): picks.append((folder, start, kinds)) or answers.pop(0))
    assert api.mods_pick() == {'type': True}
    assert api.mods_pick() == {'cancelled': True}
    assert picks[0][0] is False and picks[0][2] == ('NHL24 mod package (*.cimspkg)',)
    out = api.mods_pick()
    assert out == {'path': str(p), 'name': 'Center Ice mod', 'version': '2026.12.15'}
    snapshot_file = pathlib.Path(paths.app_path('mods', 'imports')) / (app['snap']['package']['manifest_sha256'] + '.json')
    assert snapshot_file.is_file()
    assert ctl.prefs['mods'] == {'package': str(p)}
    s = view(ctl)
    assert s['package']['path'] == str(p) and s['package']['file_count'] == 3


def test_mods_import_invalid_package_returns_error_writes_nothing(app):
    host, ctl, api, root = app['host'], app['ctl'], app['api'], app['root']
    bad = pathlib.Path(app['tmp']) / 'bad.cimspkg'
    bad.write_bytes(b'not a package')
    before_tree = fake_mods.tree_hashes(root)
    before_prefs = dict(ctl.prefs)
    out = api.mods_import(str(bad))
    assert out == {'error': 'This is not a .cimspkg mod package.'}
    assert ctl.status['tone'] == 'caution'
    assert not pathlib.Path(paths.app_path('mods', 'imports')).exists()
    assert ctl.prefs == before_prefs and 'mods' not in ctl.prefs
    assert fake_mods.tree_hashes(root) == before_tree


def test_mods_import_typed_path_normalized(app):
    host, ctl, api, p = app['host'], app['ctl'], app['api'], app['p']
    rel = os.path.relpath(str(p), os.getcwd())
    out = api.mods_import('  "' + rel + '"  ')
    assert out['path'] == os.path.abspath(str(p))
    assert ctl.prefs['mods'] == {'package': os.path.abspath(str(p))}
    assert view(ctl)['package']['path'] == os.path.abspath(str(p))


def test_mods_apply_ask_cancel_and_install(app):
    host, ctl, api, root, p = app['host'], app['ctl'], app['api'], app['root'], app['p']
    do_import(app)
    do_check(app)
    s = view(ctl)
    assert s['item']['status'] == 'stock' and s['can']['apply'] is True
    before = fake_mods.tree_hashes(root)
    qid = do_apply_ask(app)
    q = view(ctl, 'question')
    assert q['title'] == 'Install "Center Ice mod" 2026.12.15?'
    assert q['lines'][0].startswith(f'This installs the mod into {root}. It replaces 3 game files.')
    assert [b['label'] for b in q['buttons']] == ['Install', 'Cancel']
    assert [b['style'] for b in q['buttons']] == ['primary', 'plain']
    ask_answer(ctl, api, qid, 'cancel')
    assert fake_mods.tree_hashes(root) == before
    qid = do_apply_ask(app)
    ask_answer(ctl, api, qid, 'install')
    s = view(ctl)
    assert s['item']['status'] == 'installed' and s['backup']['status'] == 'installed'
    assert s['game']['problem'] == ''       # a good install shows no red line over "Installed now"
    assert s['backup']['dir'] and pathlib.Path(s['backup']['dir']).is_dir()
    assert (root / 'game' / 'Data' / 'Gen4b' / 'a.bin').read_bytes() == FILES[0]['mod_bytes']
    assert s['backup']['bytes'] > 0
    assert 'Installed "Center Ice mod" 2026.12.15: 3 files.' in ctl.status['text']
    log = '\n'.join(host.lines)
    assert s['backup']['dir'] in log
    assert app['pkg']['entries'][0]['mod_sha256'][:12] in log


def test_mods_apply_revert_busy_recheck_after_question(app, monkeypatch):
    ctl, api, root = app['ctl'], app['api'], app['root']
    do_import(app)
    do_check(app)
    before = fake_mods.tree_hashes(root)
    qid = do_apply_ask(app)
    ctl.busy = 'Saving a roster...'
    out = api.answer(qid, 'install')
    assert out == {'error': 'Wait for this to finish first: Saving a roster...'}
    ctl.busy = None
    assert fake_mods.tree_hashes(root) == before
    assert not list(pathlib.Path(paths.app_path(paths.BACKUPS, 'mods')).glob('*')) \
        if pathlib.Path(paths.app_path(paths.BACKUPS, 'mods')).exists() else True
    # do the install normally, then test the same race on the revert question
    do_apply(app)
    modded = fake_mods.tree_hashes(root)
    qid = do_revert_ask(app)
    ctl.busy = 'Saving a roster...'
    out = api.answer(qid, 'revert')
    assert out == {'error': 'Wait for this to finish first: Saving a roster...'}
    ctl.busy = None
    assert fake_mods.tree_hashes(root) == modded
    assert pathlib.Path(view(ctl)['backup']['dir']).is_dir()


def test_mods_revert_ask_cancel_and_revert(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    do_import(app)
    do_check(app)
    before = fake_mods.tree_hashes(root)
    do_apply(app)
    backup_dir = view(ctl)['backup']['dir']
    qid = do_revert_ask(app)
    q = view(ctl, 'question')
    assert q['title'] == 'Put the stock game files back?'
    assert q['lines'] == [f"This restores 3 game files in {root} from Overtime's backup."]
    assert [(b['label'], b['style']) for b in q['buttons']] == [('Revert', 'danger'), ('Cancel', 'plain')]
    ask_answer(ctl, api, qid, 'cancel')
    assert pathlib.Path(backup_dir).is_dir()
    do_revert(app)
    assert fake_mods.tree_hashes(root) == before
    assert not pathlib.Path(backup_dir).exists()
    s = view(ctl)
    assert s['item']['status'] == 'stock' and s['backup']['dir'] == ''


def test_mods_revert_says_tuner_values_stay_and_offers_to_put_them_back(app, monkeypatch):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    do_check(app)
    do_apply(app)
    before = pathlib.Path(paths.app_path('tuner', f'{ctl.builds.current.id}-before-mod.json'))
    before.parent.mkdir(parents=True, exist_ok=True)
    before.write_text('{}', encoding='utf-8')
    put_back = []
    monkeypatch.setattr(ctl.parts['tuner'], 'put_back', lambda path, progress=None: put_back.append(path) or 2)
    qid = do_revert_ask(app)
    q = view(ctl, 'question')
    assert any('tuner' in line.lower() and str(before) in line for line in q['lines'])
    assert [(b['label'], b['style']) for b in q['buttons']] == [
        ('Revert', 'danger'), ('Revert and put my tuning back', 'primary'), ('Cancel', 'plain')]
    ask_answer(ctl, api, qid, 'revert_tuning')
    assert put_back == [str(before)]
    assert 'Your earlier tuner values are back (2).' in ctl.status['text']


def test_mods_cancel_wiring(app, monkeypatch):
    ctl, api, root = app['ctl'], app['api'], app['root']
    do_import(app)
    do_check(app)
    before = fake_mods.tree_hashes(root)
    real_apply = mods_engine.apply
    entered, release = threading.Event(), threading.Event()
    count = {'n': 0}

    def gated(*a, **k):
        orig_report = k.get('report') or (lambda *x, **y: None)

        def report(text, progress=None, amount=''):
            orig_report(text, progress, amount)
            if text.startswith('Installing'):
                count['n'] += 1
                if count['n'] == 2:
                    entered.set()
                    release.wait(5)
        k['report'] = report
        return real_apply(*a, **k)
    monkeypatch.setattr(mods_engine, 'apply', gated)
    qid = do_apply_ask(app)
    api.answer(qid, 'install')
    assert entered.wait(5)
    api.mods_cancel()
    release.set()
    settle(ctl)
    assert ctl.status['text'] == 'Cancelled. The stock files were put back.'
    assert fake_mods.tree_hashes(root) == before
    assert not list(root.rglob('*.ot24-mod-new')) and not list(root.rglob('*.ot24-mod-restore'))
    assert not list(pathlib.Path(paths.app_path(paths.BACKUPS, 'mods')).glob('*')) \
        if pathlib.Path(paths.app_path(paths.BACKUPS, 'mods')).exists() else True


def test_mods_open_backup(app, monkeypatch):
    host, ctl, api = app['host'], app['ctl'], app['api']
    assert api.mods_open_backup() == {'error': 'There is no backup folder to show yet.'}
    do_import(app)
    do_check(app)
    do_apply(app)
    bdir = view(ctl)['backup']['dir']
    opened = []
    monkeypatch.setattr(host, 'open_path', opened.append)
    assert api.mods_open_backup() == {'ok': True}
    assert opened == [bdir]


def test_mods_invalid_candidate_folder_message(tmp_path, monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))
    # a build folder that has game\eboot.bin but no game\Data: a candidate that fails the shape gate
    bad = pathlib.Path(tmp_path) / 'NHL24-PC-v1.0.2'
    (bad / 'game').mkdir(parents=True)
    (bad / 'nhl24.exe').write_bytes(b'MZ')
    (bad / 'game' / 'eboot.bin').write_bytes(b'x')
    monkeypatch.setenv('OT24_HILALS_ROOT', str(bad))
    monkeypatch.setenv('OT24_HAJDEO_ROOT', str(tmp_path / 'none-hajdeo'))
    monkeypatch.setenv('OT24_VRAM_ROOT', str(tmp_path / 'none-vram'))
    host, ctl, api = app_main.build(reopen=False)
    s = view(ctl)
    assert s['game']['problem'] == mods_engine.MSG_BAD_SHAPE_DATA
    assert s['can']['apply'] is False


def test_mods_slice_can_flags_statuses(app, tmp_path):
    ctl, api, root, p = app['ctl'], app['api'], app['root'], app['p']
    s = view(ctl)
    assert set(s['can']) == {'pick', 'check', 'apply', 'revert', 'cancel', 'scan'}
    assert s['even_portraits'] is False
    assert s['item']['status'] == 'no-package' and s['can']['pick'] and not s['can']['check']
    assert s['scan'] == {'ready': False, 'types': [], 'problem': '', 'all': False, 'expected': '', 'installed': False}
    assert s['can']['scan'] is False
    do_import(app)
    s = view(ctl)
    assert s['item']['status'] == 'unknown' and s['can']['check'] and not s['can']['apply']
    do_check(app)
    s = view(ctl)
    assert s['item']['status'] == 'stock' and s['can']['apply'] is True and s['game']['problem'] == ''
    assert s['changes']['files'] == 3 and s['changes']['game_files'] == 2 and s['changes']['update_files'] == 1
    assert s['changes']['patch'] == 2 and s['changes']['add'] == 1
    # blocked by Centre Ice's own backup (presence only)
    ci = root / 'user' / 'cims_mod_backup' / 'state.json'
    ci.parent.mkdir(parents=True)
    ci.write_text('{}', encoding='utf-8')
    s = view(ctl)
    assert s['item']['status'] == 'blocked' and s['game']['problem'] == mods_engine.MSG_CENTRE_ICE_BACKUP
    assert s['can']['apply'] is False
    ci.unlink()
    assert view(ctl)['item']['status'] == 'stock'
    # installed
    do_apply(app)
    s = view(ctl)
    assert s['item']['status'] == 'installed' and s['can']['revert'] is True and not s['can']['apply']
    # partial (interrupted state on disk)
    state_file = pathlib.Path(s['backup']['dir']) / 'state.json'
    state = json.loads(state_file.read_text(encoding='utf-8'))
    state['status'] = 'installing'
    state_file.write_text(json.dumps(state), encoding='utf-8')
    s = view(ctl)
    assert s['item']['status'] == 'partial' and s['game']['problem'] == mods_engine.MSG_INSTALLING
    assert not s['can']['apply'] and s['can']['revert'] is True
    state['status'] = 'installed'
    state_file.write_text(json.dumps(state), encoding='utf-8')
    # outdated takes precedence over conflict when the state's package differs
    p2 = fake_mods.make_package(pathlib.Path(tmp_path) / 'm2.cimspkg', FILES, version='2026.12.14')
    api.mods_import(str(p2))
    s = view(ctl)
    assert s['item']['status'] == 'outdated' and s['game']['problem'] == mods_engine.MSG_OUTDATED
    assert not s['can']['apply'] and s['can']['revert'] is True
    do_revert(app)
    # conflict after a stock file is changed
    target = root / 'game' / 'Data' / 'Gen4b' / 'a.bin'
    target.write_bytes(b'changed by hand')
    api.mods_import(str(p))
    do_check(app)
    s = view(ctl)
    assert s['item']['status'] == 'conflict' and not s['can']['apply']
    assert any(pr['path'] == 'game\\Data\\Gen4b\\a.bin' for pr in s['changes']['problems'])


def test_mods_slice_never_raises_on_corrupt_backup(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    do_import(app)
    do_check(app)
    do_apply(app)
    bdir = pathlib.Path(view(ctl)['backup']['dir'])
    (bdir / 'state.json').write_text(json.dumps({'root': str(root), 'schema': 99}), encoding='utf-8')
    before_tree = fake_mods.tree_hashes(root)
    before_files = {p.name: p.read_bytes() for p in bdir.iterdir() if p.is_file()}
    s = view(ctl)
    assert s['item']['status'] == 'blocked' and s['backup']['status'] == 'unreadable'
    assert s['backup']['problem'] == mods_engine.MSG_BACKUP_UNREADABLE
    assert s['game']['problem'] == mods_engine.MSG_BACKUP_UNREADABLE
    assert not s['can']['apply'] and not s['can']['revert']
    assert api.mods_apply() == {'error': mods_engine.MSG_BACKUP_UNREADABLE}
    assert api.mods_revert() == {'error': mods_engine.MSG_BACKUP_UNREADABLE}
    assert fake_mods.tree_hashes(root) == before_tree
    assert {p.name: p.read_bytes() for p in bdir.iterdir() if p.is_file()} == before_files


def test_mods_corrupt_backup_other_root_noted_not_blocking(tmp_path, monkeypatch):
    root, p, pkg, snap = setup_env(tmp_path, monkeypatch)
    host, ctl, api = app_main.build(reopen=False)
    app = {'root': root, 'p': p, 'pkg': pkg, 'snap': snap, 'host': host, 'ctl': ctl, 'api': api, 'tmp': tmp_path}
    do_import(app)
    do_check(app)
    other_dir = pathlib.Path(paths.app_path(paths.BACKUPS, 'mods')) / 'other'
    other_dir.mkdir(parents=True)
    (other_dir / 'state.json').write_text(json.dumps({'root': 'C:\\OtherGame', 'schema': 99}), encoding='utf-8')
    s = view(ctl)
    assert s['item']['status'] == 'stock' and s['backup']['status'] == ''
    assert any('could not be read' in n for n in s['notes'])
    assert do_apply(app) == 'installed'


def test_mods_prefs_path_only(app):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    assert ctl.prefs['mods'] == {'package': str(app['p'])}
    prefs_text = pathlib.Path(paths.app_path('settings.json')).read_text(encoding='utf-8')
    prefs_json = json.loads(prefs_text)
    assert prefs_json == {'mods': {'package': str(app['p'])}}
    assert app['snap']['package']['manifest_sha256'] not in prefs_text
    assert 'stock_sha256' not in prefs_text and 'entries' not in prefs_text
    snapshot_file = pathlib.Path(paths.app_path('mods', 'imports')) / (
        app['snap']['package']['manifest_sha256'] + '.json')
    assert snapshot_file.is_file()
    assert 'entries' in json.loads(snapshot_file.read_text(encoding='utf-8'))


def test_mods_started_shown_start_no_write_no_network_no_hash(app, monkeypatch):
    ctl, api, p, root = app['ctl'], app['api'], app['p'], app['root']
    do_import(app)
    watched = ['backups/mods', 'mods/imports', 'cache/mods']
    real_sha = hashlib.sha256

    def snapshot():
        out = {}
        for rel in watched:
            folder = pathlib.Path(paths.app_path(*rel.split('/')))
            if not folder.exists():
                out[rel] = None
            else:
                out[rel] = sorted((str(x.relative_to(folder)), x.read_bytes()) for x in folder.rglob('*') if x.is_file())
        prefs_file = pathlib.Path(paths.app_path('settings.json'))
        out['prefs'] = prefs_file.read_bytes() if prefs_file.exists() else None
        tree = {}
        for pth in sorted(root.rglob('*')):
            if pth.is_file():
                data = pth.read_bytes()
                tree[pth.relative_to(root).as_posix()] = (len(data), real_sha(data).hexdigest())
        out['tree'] = tree
        return out
    before = snapshot()
    # no hashing, no network, no opening the package file
    def no_hash(*a, **k):
        raise AssertionError('hash_file called during started/shown')
    monkeypatch.setattr(mods_engine, 'hash_file', no_hash)
    monkeypatch.setattr(hashlib, 'sha256', no_hash)
    real_socket = socket.socket

    class NoSocket:
        def __init__(self, *a, **k):
            raise AssertionError('network attempted')
    monkeypatch.setattr(socket, 'socket', NoSocket)
    real_open = builtins.open

    def guarded_open(file, *a, **k):
        if str(file).lower().endswith('.cimspkg'):
            raise AssertionError('the package file was opened during started/shown')
        return real_open(file, *a, **k)
    monkeypatch.setattr(builtins, 'open', guarded_open)
    part = ctl.parts['mods']
    part.started()
    part.shown()
    assert snapshot() == before
    # Shell.tab remembers the tab in settings (0.2.0): moving to Mods writes only that one key.
    api.tab('mods')
    view(ctl)
    view(ctl, 'rosterupdate')
    after = snapshot()
    prefs_before = json.loads(before['prefs']) if before['prefs'] else {}
    prefs_before['tab_name'] = 'mods'
    assert json.loads(after['prefs']) == prefs_before
    assert {k: v for k, v in after.items() if k != 'prefs'} == {k: v for k, v in before.items() if k != 'prefs'}
    monkeypatch.setattr(socket, 'socket', real_socket)


def test_mods_check_cache_then_apply_rehashes(app, monkeypatch):
    ctl, api, root = app['ctl'], app['api'], app['root']
    do_import(app)
    real_hash = mods_engine.hash_file
    calls = {'n': 0}

    def counting(path, progress=None, cancelled=None):
        calls['n'] += 1
        return real_hash(path, progress, cancelled)
    monkeypatch.setattr(mods_engine, 'hash_file', counting)
    do_check(app)
    first = calls['n']
    assert first >= 2
    do_check(app)
    second = calls['n'] - first
    assert second < first
    assert pathlib.Path(paths.app_path('cache', 'mods', 'hashes.json')).is_file()
    # cache write failure is non-fatal
    real_replace = mods_ctl.durable.replace
    monkeypatch.setattr(mods_ctl.durable, 'replace', lambda *a, **k: (_ for _ in ()).throw(OSError('read only')))
    do_check(app)
    assert view(ctl)['item']['status'] == 'stock'
    assert 'match' in ctl.status['text']
    monkeypatch.setattr(mods_ctl.durable, 'replace', real_replace)
    # change bytes preserving size and mtime: Check may use the cache, but Apply re-hashes and refuses
    target = root / 'game' / 'Data' / 'Gen4b' / 'a.bin'
    st = target.stat()
    target.write_bytes(b'Z' * st.st_size)
    os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
    before_calls = calls['n']
    qid = do_apply_ask(app)
    ask_answer(ctl, api, qid, 'install')
    assert calls['n'] > before_calls
    assert ctl.status['text'].startswith('Your game files do not match the stock version this mod needs:')
    assert 'game\\Data\\Gen4b\\a.bin' in ctl.status['text']
    assert target.read_bytes() == b'Z' * st.st_size
    assert not list(root.rglob('*.ot24-mod-new'))


def test_mods_started_snapshot_scan_cap(tmp_path, monkeypatch):
    root, p, pkg, snap = setup_env(tmp_path, monkeypatch)
    app_dir = pathlib.Path(paths.app_path())
    imports = app_dir / 'mods' / 'imports'
    imports.mkdir(parents=True)
    (app_dir / 'settings.json').write_text(json.dumps({'mods': {'package': str(p)}}), encoding='utf-8')
    for i in range(65):
        s = copy.deepcopy(snap)
        s['package']['path'] = str(tmp_path / f'unrelated-{i}.cimspkg')
        f = imports / f'u{i:02d}.json'
        f.write_text(json.dumps(s), encoding='utf-8')
        os.utime(f, (2000 + i, 2000 + i))
    match = copy.deepcopy(snap)
    match_file = imports / 'match.json'
    match_file.write_text(json.dumps(match), encoding='utf-8')
    os.utime(match_file, (1000, 1000))
    before = sorted((x.name, x.stat().st_mtime_ns, x.read_bytes()) for x in imports.iterdir())
    host, ctl, api = app_main.build(reopen=False)
    part = ctl.parts['mods']
    assert part.package is None
    assert mods_ctl.NOTE_TOO_MANY in '\n'.join(host.lines + [pathlib.Path(paths.app_path('logs', 'app.log')).read_text(encoding='utf-8')]) \
        if pathlib.Path(paths.app_path('logs', 'app.log')).exists() else mods_ctl.NOTE_TOO_MANY in '\n'.join(host.lines)
    assert sorted((x.name, x.stat().st_mtime_ns, x.read_bytes()) for x in imports.iterdir()) == before
    assert ctl.prefs['mods'] == {'package': str(p)}


def test_mods_revert_state_changed_after_question(app):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    do_check(app)
    do_apply(app)
    bdir = pathlib.Path(view(ctl)['backup']['dir'])
    tree = fake_mods.tree_hashes(app['root'])
    qid = do_revert_ask(app)
    moved = pathlib.Path(str(bdir) + '-moved')
    os.rename(bdir, moved)
    out = api.answer(qid, 'revert')
    settle(ctl)
    assert out == {'error': 'The mod backup changed. Press Revert again.'}
    assert fake_mods.tree_hashes(app['root']) == tree
    assert moved.is_dir()


def test_mods_launcher_at_build_root_refused(tmp_path, monkeypatch):
    # shared game root G differs from the registered build root B
    shared = pathlib.Path(tmp_path) / 'shared-game'
    fake_mods.make_game(shared, update='01.60')
    build_root = make_build_root(tmp_path)
    # build B points at its own game; Setup's shared game is G
    p = fake_mods.make_package(pathlib.Path(tmp_path) / 'm.cimspkg', FILES)
    pkg = mods_pkg.read_package(str(p))
    snap = mods_pkg.snapshot_model(pkg)
    fake_mods.set_stock(shared, p)
    monkeypatch.setattr(procs, 'processes', lambda: [(7, 'launcher.exe')])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: str(build_root / 'launcher.exe'))
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))
    monkeypatch.setenv('OT24_HILALS_ROOT', str(build_root))
    monkeypatch.setenv('OT24_HAJDEO_ROOT', str(pathlib.Path(tmp_path) / 'none-hajdeo'))
    monkeypatch.setenv('OT24_VRAM_ROOT', str(pathlib.Path(tmp_path) / 'none-vram'))
    app_dir = pathlib.Path(paths.app_path())
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / 'settings.json').write_text(json.dumps({'setup': {'game': str(shared / 'game')}}), encoding='utf-8')
    host, ctl, api = app_main.build(reopen=False)
    a = {'root': shared, 'p': p, 'pkg': pkg, 'snap': snap, 'host': host, 'ctl': ctl, 'api': api, 'tmp': tmp_path}
    s = view(ctl)
    assert s['game']['root'] == str(shared)
    assert s['game']['problem'] == mods_engine.MSG_LAUNCHER
    do_import(a)
    assert api.mods_check() == {'error': mods_engine.MSG_LAUNCHER}
    assert not ctl.busy
    assert api.mods_apply() == {'error': mods_engine.MSG_LAUNCHER}
    assert view(ctl, 'question') is None
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    s = view(ctl)
    assert s['game']['problem'] == mods_engine.MSG_LAUNCHER_UNKNOWN
    assert api.mods_check() == {'error': mods_engine.MSG_LAUNCHER_UNKNOWN}


def test_mods_check_revalidates_package_identity(app):
    ctl, api, p, root = app['ctl'], app['api'], app['p'], app['root']
    do_import(app)
    raw = bytearray(p.read_bytes())
    at = raw.index(b'Center Ice mod')
    raw[at] = ord('X')
    p.write_bytes(raw)
    before = fake_mods.tree_hashes(root)
    run(ctl, api.mods_check)
    assert ctl.status['text'] == mods_pkg.IDENTITY_MESSAGE and ctl.status['tone'] == 'bad'
    assert view(ctl)['message'] == mods_pkg.IDENTITY_MESSAGE
    assert fake_mods.tree_hashes(root) == before
    p.unlink()
    run(ctl, api.mods_check)
    assert ctl.status['text'] == mods_pkg.IDENTITY_MESSAGE
    assert fake_mods.tree_hashes(root) == before


def test_mods_apply_reverts_and_logs(app):
    host, ctl, api, root = app['host'], app['ctl'], app['api'], app['root']
    do_import(app)
    do_check(app)
    before = fake_mods.tree_hashes(root)
    do_apply(app)
    s = view(ctl)
    assert s['item']['status'] == 'installed'
    do_revert(app)
    s = view(ctl)
    assert s['item']['status'] == 'stock' and s['backup']['dir'] == ''
    assert fake_mods.tree_hashes(root) == before
    log = '\n'.join(host.lines)
    for e in app['snap']['entries']:
        if e.get('mod_sha256'):
            assert e['mod_sha256'][:12] in log
            assert e['mod_sha256'] not in log          # short hashes only in the log
    assert 'Restored game\\Data\\Gen4b\\a.bin' in log
    assert 'Put the stock game files back (3 files).' in log
    assert 'Mod backup:' in log


def test_mods_ctl_pkg_engine_call_contract(app, monkeypatch):
    ctl, api, p, root = app['ctl'], app['api'], app['p'], app['root']
    rec = {'verify': [], 'check': [], 'disk': [], 'apply': [], 'revert': []}
    real_verify = mods_pkg.verify_package_identity
    real_check = mods_engine.check_entries
    real_disk = mods_engine.disk_plan
    real_apply = mods_engine.apply
    real_revert = mods_engine.revert

    def verify(a, b):
        rec['verify'].append((a, b))
        return real_verify(a, b)

    def check(*a, **k):
        rec['check'].append((a, k))
        return real_check(*a, **k)

    def disk(*a, **k):
        rec['disk'].append((a, k))
        return real_disk(*a, **k)

    def apply(*a, **k):
        rec['apply'].append((a, k))
        return real_apply(*a, **k)

    def revert(*a, **k):
        rec['revert'].append((a, k))
        return real_revert(*a, **k)
    monkeypatch.setattr(mods_pkg, 'verify_package_identity', verify)
    monkeypatch.setattr(mods_engine, 'check_entries', check)
    monkeypatch.setattr(mods_engine, 'disk_plan', disk)
    monkeypatch.setattr(mods_engine, 'apply', apply)
    monkeypatch.setattr(mods_engine, 'revert', revert)
    do_import(app)
    do_check(app)
    do_apply(app)
    do_revert(app)
    snap = ctl.parts['mods'].package
    assert snap['package']['manifest_sha256'] == app['snap']['package']['manifest_sha256']
    assert rec['verify'] and any(x[0] == snap['package']['path'] and x[1] is snap for x in rec['verify'])
    assert rec['check'] and any(x[0][0] == str(root) and isinstance(x[0][1], list) and x[0][1] == snap['entries']
                                for x in rec['check'])
    assert rec['disk'] and any(x[0][1] == snap['entries'] and isinstance(x[0][1], list) for x in rec['disk'])
    assert rec['apply']
    a, k = rec['apply'][0]
    assert a[0] == str(root)
    assert a[2] is snap
    package = a[1]
    assert package is not snap and package['format'] == 1 and 'schema' not in package
    assert package['package']['manifest_sha256'] == snap['package']['manifest_sha256']
    assert package['entries'] == snap['entries']
    assert a[3] == paths.app_path(paths.BACKUPS, 'mods')
    assert rec['revert']
    ra, rk = rec['revert'][0]
    assert ra[0] == str(root) and isinstance(ra[1], dict) and ra[1].get('dir') == ra[2]


def test_mods_revert_conflict_check_cancel(app, monkeypatch):
    ctl, api, root = app['ctl'], app['api'], app['root']
    stock_tree = fake_mods.tree_hashes(root)
    do_import(app)
    do_check(app)
    do_apply(app)
    before = fake_mods.tree_hashes(root)
    bdir = pathlib.Path(view(ctl)['backup']['dir'])
    real_hash = mods_engine.hash_file
    armed = {'once': True}

    def cancel_on_hash(path, progress=None, cancelled=None):
        if armed['once']:
            armed['once'] = False
            ctl.parts['mods']._stop.set()
        return real_hash(path, progress, cancelled)
    monkeypatch.setattr(mods_engine, 'hash_file', cancel_on_hash)
    qid = do_revert_ask(app)
    ask_answer(ctl, api, qid, 'revert')
    assert ctl.status['text'] == 'Cancelled. Nothing was changed.'
    assert fake_mods.tree_hashes(root) == before and bdir.is_dir()
    monkeypatch.setattr(mods_engine, 'hash_file', real_hash)
    do_revert(app)
    assert fake_mods.tree_hashes(root) == stock_tree
    assert not bdir.exists()


def test_mods_job_process_list_oserror(app, monkeypatch):
    ctl, api, root = app['ctl'], app['api'], app['root']
    do_import(app)
    do_check(app)
    do_apply(app)
    tree = fake_mods.tree_hashes(root)
    bdir = view(ctl)['backup']['dir']
    monkeypatch.setattr(procs, 'processes', lambda: (_ for _ in ()).throw(OSError('no list')))
    s = view(ctl)
    assert s['game']['problem'] == mods_engine.MSG_PROCESSES and s['item']['status'] == 'blocked'
    assert not s['can']['apply'] and not s['can']['revert']
    assert api.mods_revert() == {'error': mods_engine.MSG_PROCESSES}
    assert fake_mods.tree_hashes(root) == tree and pathlib.Path(bdir).is_dir()
    # after putting the processes list back, revert works; then apply is refused by the same message
    monkeypatch.setattr(procs, 'processes', lambda: [])
    do_revert(app)
    do_check(app)
    monkeypatch.setattr(procs, 'processes', lambda: (_ for _ in ()).throw(OSError('no list')))
    before = fake_mods.tree_hashes(root)
    assert api.mods_apply() == {'error': mods_engine.MSG_PROCESSES}
    assert fake_mods.tree_hashes(root) == before


def test_mods_show_started_interruption_reports_partial(app):
    ctl, api, root = app['ctl'], app['api'], app['root']
    do_import(app)
    do_check(app)
    before = fake_mods.tree_hashes(root)
    do_apply(app)
    bdir = pathlib.Path(view(ctl)['backup']['dir'])
    state_file = bdir / 'state.json'
    state = json.loads(state_file.read_text(encoding='utf-8'))
    state['status'] = 'installing'
    state_file.write_text(json.dumps(state), encoding='utf-8')
    host2, ctl2, api2 = app_main.build(reopen=False)
    part = ctl2.parts['mods']
    assert part.package is not None
    s = view(ctl2)
    assert s['item']['status'] == 'partial' and s['game']['problem'] == mods_engine.MSG_INSTALLING
    assert s['can']['apply'] is False and s['can']['revert'] is True
    assert api2.mods_apply() == {'error': mods_engine.MSG_INSTALLING}
    a2 = {'root': root, 'p': app['p'], 'pkg': app['pkg'], 'snap': app['snap'], 'host': host2, 'ctl': ctl2,
          'api': api2, 'tmp': app['tmp']}
    do_revert(a2)
    assert fake_mods.tree_hashes(root) == before
    assert not bdir.exists()


def test_mods_apply_revert_notifies_suite_and_check_flags(app, monkeypatch):
    ctl, api = app['ctl'], app['api']
    suite = ctl.parts['suite']
    calls = []
    orig = suite.on_mods_changed

    def spy(action='changed'):
        calls.append(action)
        return orig(action)
    monkeypatch.setattr(suite, 'on_mods_changed', spy)
    do_import(app)
    s = view(ctl)
    assert s['can']['check'] is True and s['check_needed'] is True and s['check_confirmed'] is False
    assert s['check_state'] == 'needed'
    do_check(app)
    s = view(ctl)
    assert s['item']['status'] == 'stock'
    assert s['can']['check'] is False and s['check_needed'] is False and s['check_confirmed'] is True
    assert s['check_state'] == 'confirmed'
    do_apply(app)
    assert calls == ['installed']
    s = view(ctl)
    assert s['item']['status'] == 'installed' and s['check_confirmed'] is True
    assert s['can']['check'] is False
    assert 'Mod package installed; Suite synced to current game files.' in \
        ctl.host.sources['suite']()['message']
    do_revert(app)
    assert calls == ['installed', 'reverted']
    s = view(ctl)
    assert s['item']['status'] == 'stock' and s['check_confirmed'] is True
    assert s['can']['check'] is False
    assert 'Mod package reverted; Suite synced to current game files.' in \
        ctl.host.sources['suite']()['message']
    # A game file change makes the fresh check stale again and re-enables Check game.
    target = app['root'] / 'game' / 'Data' / 'Gen4b' / 'a.bin'
    target.write_bytes(target.read_bytes() + b'X')
    s = view(ctl)
    assert s['check_confirmed'] is False and s['check_needed'] is True and s['can']['check'] is True


def test_mods_starts_empty_when_the_remembered_package_file_is_gone(tmp_path, monkeypatch):
    root, p, pkg, snap = setup_env(tmp_path, monkeypatch)
    host, ctl, api = app_main.build(reopen=False)
    a = {'root': root, 'p': p, 'pkg': pkg, 'snap': snap, 'host': host, 'ctl': ctl, 'api': api, 'tmp': tmp_path}
    assert do_import(a)['name'] == snap['name']
    p.unlink()
    host2, ctl2, api2 = app_main.build(reopen=False)
    s = view(ctl2)
    assert s['package']['path'] == '' and s['package']['name'] == ''
    assert s['item']['status'] == 'no-package' and s['item']['name'] == ''
    assert s['can']['apply'] is False and s['can']['revert'] is False


def test_mods_starts_empty_when_the_remembered_package_is_in_another_overtime_folder(tmp_path, monkeypatch):
    other = tmp_path / 'Old Overtime'
    other.mkdir()
    (other / 'OvertimeNHL24.exe').write_bytes(b'MZ')
    root, p, pkg, snap = setup_env(tmp_path, monkeypatch, package_name='Old Overtime/m.cimspkg')
    host, ctl, api = app_main.build(reopen=False)
    a = {'root': root, 'p': p, 'pkg': pkg, 'snap': snap, 'host': host, 'ctl': ctl, 'api': api, 'tmp': tmp_path}
    assert do_import(a)['name'] == snap['name']
    assert view(ctl)['package']['name'] == snap['name']
    host2, ctl2, api2 = app_main.build(reopen=False)
    s = view(ctl2)
    assert s['package']['path'] == '' and s['package']['name'] == ''
    assert s['item']['status'] == 'no-package' and s['item']['name'] == ''


def test_mods_revert_works_with_the_package_file_gone_and_keeps_the_installed_name(tmp_path, monkeypatch):
    root, p, pkg, snap = setup_env(tmp_path, monkeypatch)
    host, ctl, api = app_main.build(reopen=False)
    a = {'root': root, 'p': p, 'pkg': pkg, 'snap': snap, 'host': host, 'ctl': ctl, 'api': api, 'tmp': tmp_path}
    before = fake_mods.tree_hashes(root)
    assert do_import(a)['name'] == snap['name']
    do_check(a)
    assert do_apply(a) == 'installed'
    p.unlink()
    host2, ctl2, api2 = app_main.build(reopen=False)
    s = view(ctl2)
    assert s['item']['status'] == 'installed'
    assert s['item']['name'] == snap['name'] and s['item']['version'] == snap['version']
    assert s['package']['name'] == snap['name'] and s['package']['path'] == ''
    assert s['can']['revert'] is True
    reply = api2.mods_revert()
    assert 'asked' in reply, reply
    api2.answer(reply['asked'], 'revert')
    settle(ctl2)
    assert fake_mods.tree_hashes(root) == before
    s2 = view(ctl2)
    assert s2['item']['status'] == 'no-package' and s2['package']['name'] == ''


def test_mods_page_shows_the_path_only_on_hover_and_names_only_the_chosen_package():
    js = (pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'mods.js').read_text(encoding='utf-8')
    assert 'PathText path=${p.path}' not in js
    assert 'title=${p.path}' in js
    assert 'Choose a mod package' in js
