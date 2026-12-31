"""A game folder a mod was in before: the files the mod adds may still be there, and the files it changes may still be
changed. A new file that is exactly the mod's is no obstacle; anything else is said in plain words."""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

import fake_mods
from overtime_roster.app import mods_engine, mods_pkg, patch_ctl, paths, procs
from overtime_roster.window import main as app_main
from test_mods_engine import GI, Usage
from test_mods_tab import do_apply, do_check, do_import, do_revert, setup_env, view
from test_suite_second_look import EDGE, NODE, SCREENSHOT_APP, SOURCE, free_port, stop, wait_for

NEW = 'game-UPDATE\\Patch\\Gen4b\\new.cas'
CHANGED = 'game\\Data\\Gen4b\\a.cas'
FILES = [{'path': CHANGED, 'action': 'patch', 'stock_bytes': b'original' * 8, 'mod_bytes': b'modded!!' * 8},
         {'path': NEW, 'action': 'add', 'mod_bytes': b'a file the mod brings'}]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))


def world(tmp_path, files=FILES):
    root = pathlib.Path(tmp_path) / 'root'
    fake_mods.make_game(root, update='01.60')
    p = fake_mods.make_package(pathlib.Path(tmp_path) / 'm.cimspkg', files)
    fake_mods.set_stock(root, p)
    pkg = mods_pkg.read_package(str(p))
    return root, pkg, mods_pkg.snapshot_model(pkg), paths.app_path(paths.BACKUPS, 'mods')


def put(root, rel, data):
    path = root.joinpath(*rel.split('\\'))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_a_new_file_left_from_before_does_not_stop_the_install_and_revert_takes_it_out(tmp_path):
    root, pkg, snap, backups = world(tmp_path)
    stock = fake_mods.tree_hashes(root)
    left = put(root, NEW, b'a file the mod brings')
    assert mods_engine.check_entries(str(root), snap['entries'])['counts']['stock'] == 2
    mods_engine.apply(str(root), pkg, snap, backups)
    assert left.read_bytes() == b'a file the mod brings'
    state = mods_engine.find_states(str(root), backups)['states'][0]
    mods_engine.revert(str(root), state, state['dir'])
    assert fake_mods.tree_hashes(root) == stock                  # the stock game has no such file


@pytest.mark.parametrize('change', [None, b'grown by the step after the install', b''])
def test_a_failed_install_leaves_the_file_that_was_there(tmp_path, change):
    """`change`: what the step after the install did to that file before it failed."""
    root, pkg, snap, backups = world(tmp_path)
    left = put(root, NEW, b'a file the mod brings')
    before = fake_mods.tree_hashes(root)

    def finish(state, save, data):
        if change is not None:
            left.write_bytes(left.read_bytes() + change if change else b'x' * left.stat().st_size)
        raise mods_engine.ModsError('the step after the install failed.')
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups, finish=finish)
    assert 'The stock files were put back' in str(err.value)
    assert fake_mods.tree_hashes(root) == before
    assert mods_engine.find_states(str(root), backups)['states'] == []


def test_a_new_file_with_other_content_is_still_refused(tmp_path):
    root, pkg, snap, backups = world(tmp_path)
    put(root, NEW, b'something else of the size')
    before = fake_mods.tree_hashes(root)
    with pytest.raises(mods_engine.ModsError):
        mods_engine.apply(str(root), pkg, snap, backups)
    assert fake_mods.tree_hashes(root) == before


def build_app(tmp_path, monkeypatch):
    root, p, pkg, snap = setup_env(tmp_path, monkeypatch, files=FILES)
    host, ctl, api = app_main.build(reopen=False)
    return {'root': root, 'p': p, 'pkg': pkg, 'snap': snap, 'host': host, 'ctl': ctl, 'api': api, 'tmp': tmp_path}


def test_the_mods_tab_is_ready_to_install_over_a_left_new_file(tmp_path, monkeypatch):
    app = build_app(tmp_path, monkeypatch)
    put(app['root'], NEW, b'a file the mod brings')
    do_import(app)
    do_check(app)
    s = view(app['ctl'])
    assert s['item']['status'] == 'stock' and s['can']['apply'] is True, s['message']
    assert s['changes']['problems'] == []
    assert do_apply(app) == 'installed'
    do_revert(app)
    assert not app['root'].joinpath(*NEW.split('\\')).exists()


@pytest.mark.parametrize('rel,data,says', [(CHANGED, b'modded!!' * 8, 'already has this mod'),
                                           (CHANGED, b'another!' * 8, 'is not the original'),
                                           (NEW, b'another', 'delete the listed files your originals do not have')])
def test_the_mods_tab_says_what_is_wrong_and_what_to_do(tmp_path, monkeypatch, rel, data, says):
    app = build_app(tmp_path, monkeypatch)
    put(app['root'], rel, data)
    do_import(app)
    do_check(app)
    s = view(app['ctl'])
    text = s['changes']['conflict']
    assert s['item']['status'] == 'conflict' and not s['can']['apply'] and s['can']['check']
    assert says in text and 'Copy your original game' in text and text.endswith('then press Check game.')
    assert '.cas' not in text and '\n' not in text                # the files are in the closed list, not in the sentence
    assert s['game']['problem'] == ''                             # said once, not on both cards
    reply = app['api'].mods_apply()
    assert reply['error'] == text


@pytest.mark.skipif(NODE is None or EDGE is None, reason='node or Microsoft Edge is not installed')
def test_the_mods_page_keeps_its_file_list_closed_and_its_buttons_off_it(tmp_path):
    work = tmp_path / 'world'
    work.mkdir()
    web_port, dbg_port = free_port(), free_port()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    app = edge = None
    try:
        app = subprocess.Popen([sys.executable, '-u', str(SCREENSHOT_APP), str(web_port), str(work)], cwd=str(SOURCE),
                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding='utf-8', errors='replace')
        base = f'http://127.0.0.1:{web_port}/'
        assert wait_for(base, app), 'the made-up app did not start'
        url = base
        for _ in range(20):
            url = next((w for w in app.stdout.readline().split() if w.startswith('http://127.0.0.1:')), url)
            if url != base:
                break
        assert url != base, 'the made-up app did not print its token URL'
        # twelve changed files, eight of them already modded, in the made-up game: more than the card is high
        root = work / 'NHL24-PC-v1.0.2'
        files = [{'path': f'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_05\\cas_{i:02d}.cas', 'action': 'patch',
                  'stock_bytes': b'original', 'mod_bytes': b'modded!!'} for i in range(12)]
        package = work / 'packages' / 'conflict.cimspkg'
        fake_mods.make_package(package, files)
        for i, f in enumerate(files):
            put(root, f['path'], b'modded!!' if i < 8 else b'another!')
        edge = subprocess.Popen([EDGE, '--headless=new', '--disable-gpu', '--no-first-run',
                                 f'--remote-debugging-port={dbg_port}', f'--user-data-dir={work / "edge"}', 'about:blank'],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert wait_for(f'http://127.0.0.1:{dbg_port}/json/version', edge), 'headless Edge did not start'
        harness = pathlib.Path(__file__).with_name('mods_conflict_harness.mjs')
        shots = [os.environ['OT24_MODS_SHOTS']] if os.environ.get('OT24_MODS_SHOTS') else []
        done = subprocess.run([NODE, str(harness), str(dbg_port), url, str(package), *shots], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=200)
        out = (done.stdout or '') + (done.stderr or '')
        assert done.returncode == 0 and 'MODS CONFLICT PAGE OK' in out, out[-6000:]
    finally:
        stop(edge)
        stop(app)
        if app is not None and app.stdout:
            app.stdout.close()


@pytest.mark.parametrize('stopped', [True, False])
def test_check_with_a_backup_of_this_folder_points_to_revert_not_to_new_copies(tmp_path, monkeypatch, stopped):
    """An install that stopped half way, or another version of the mod: Overtime has the backup, so nobody has to copy the game."""
    app = build_app(tmp_path, monkeypatch)
    do_import(app)
    do_check(app)
    do_apply(app)
    if stopped:
        state_file = pathlib.Path(view(app['ctl'])['backup']['dir']) / 'state.json'
        state = json.loads(state_file.read_text(encoding='utf-8'))
        state['status'] = 'installing'
        state_file.write_text(json.dumps(state), encoding='utf-8')
    else:
        do_import(app, fake_mods.make_package(pathlib.Path(tmp_path) / 'm2.cimspkg', FILES, version='2026.12.14'))
    do_check(app)
    text = app['ctl'].status['text']
    assert text == (mods_engine.MSG_INSTALLING if stopped else mods_engine.MSG_OUTDATED), text
    assert 'Copy your original' not in text
