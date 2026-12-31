"""The ten everyday tasks from docs/UI-INVENTORY.md with a made-up controller and no mouse.

Runs the made-up app of tools/screenshot_app.py in headless Edge and drives it from tests/pad_tasks_harness.mjs:
the page's navigator.getGamepads is replaced by a fake standard pad, and only js/pad.js moves focus and picks
controls. No mouse event is sent. What a pad cannot do is named here and proven by the page:

- A Windows file or folder picker is a system dialog, outside the page. For Mods' Choose mod package and a jersey's
  Replace the test lets the page ask Python for the picker (it returns `type: true`), then uses the page's own typed
  path field and its Use this package / Replace button with the Windows touch keyboard (Input.insertText). The same
  typed-path route is on the other Suite dialogs; the test proves it is reachable by the pad.
- The made-up world is not the Tallcedar-native build (so the real Tuner refuses) and has no Oodle DLL (so reading the
  game's jerseys refuses in words). For the pad path the test uses the ready states the real app pushes when those
  checks pass: a made-up ready jersey list, a made-up ready Tuner with two rows, and the checked prospects / newer
  app answers. The refusals that do happen are asserted too.
"""
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT
HARNESS = pathlib.Path(__file__).with_name('pad_tasks_harness.mjs')
SCREENSHOT_APP = ROOT / 'tools' / 'screenshot_app.py'
NODE = shutil.which('node')

TEN_TASKS = (
    'Play',
    'Update the roster',
    'Add prospects',
    'Change a player',
    'Lines',
    'Install a package',
    'Change a jersey',
    'Scorebug',
    'Tune',
    'Update the app',
)


def edge_path():
    found = shutil.which('msedge')
    if found:
        return found
    for base in (os.environ.get('PROGRAMFILES(X86)'), os.environ.get('PROGRAMFILES'), os.environ.get('LOCALAPPDATA')):
        if not base:
            continue
        p = pathlib.Path(base) / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe'
        if p.is_file():
            return str(p)
    return None


EDGE = edge_path()
pytestmark = pytest.mark.skipif(NODE is None, reason='node is not installed')


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def wait_for(url, proc, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        if proc.poll() is not None:
            return False
        try:
            urllib.request.urlopen(url, timeout=1).close()
            return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)
    return False


def stop(proc):
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def test_harness_names_all_ten_tasks_and_never_uses_a_mouse():
    text = HARNESS.read_text(encoding='utf-8')
    for task in TEN_TASKS:
        assert task in text, task
    assert 'Input.dispatchMouseEvent' not in text
    assert 'elementFromPoint' not in text
    assert 'getGamepads' in text and "mapping: 'standard'" in text
    assert 'touch keyboard' in text and 'overtime24.pad.touchnote' in text
    assert 'modal-back' in text and 'Input.insertText' in text


@pytest.mark.skipif(EDGE is None, reason='Microsoft Edge is not installed')
def test_ten_tasks_with_a_made_up_controller(tmp_path):
    work = tmp_path / 'world'
    work.mkdir()
    web_port, dbg_port = free_port(), free_port()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    app = edge = None
    try:
        app = subprocess.Popen(
            [sys.executable, '-u', str(SCREENSHOT_APP), str(web_port), str(work)],
            cwd=str(SOURCE), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
        base = f'http://127.0.0.1:{web_port}/'
        assert wait_for(base, app), 'the made-up app did not start'
        url = base
        for _ in range(20):
            line = app.stdout.readline()
            if not line:
                break
            for word in line.split():
                if word.startswith('http://127.0.0.1:'):
                    url = word
                    break
            if url != base:
                break
        if url == base:
            # the URL line was printed before the server started; the token is not needed for localhost? it is
            raise AssertionError('the made-up app did not print its token URL')
        edge = subprocess.Popen(
            [EDGE, '--headless=new', '--disable-gpu', '--no-first-run',
             f'--remote-debugging-port={dbg_port}', f'--user-data-dir={work / "edge"}', 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert wait_for(f'http://127.0.0.1:{dbg_port}/json/version', edge), 'headless Edge did not start'
        package = work / 'packages' / 'Demo roster pack.cimspkg'
        done = subprocess.run(
            [NODE, str(HARNESS), str(dbg_port), url, str(package)],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
        out = (done.stdout or '') + (done.stderr or '')
        assert done.returncode == 0, out[-4000:]
        assert 'PAD TASKS OK' in out, out[-3000:]
    finally:
        stop(edge)
        stop(app)
        if app is not None and app.stdout:
            app.stdout.close()

WALK = pathlib.Path(__file__).with_name('pad_walk_harness.mjs')


@pytest.mark.skipif(EDGE is None, reason='Microsoft Edge is not installed')
def test_pad_walks_every_page_and_every_dropdown(tmp_path):
    work = tmp_path / 'world'
    work.mkdir()
    web_port, dbg_port = free_port(), free_port()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    app = edge = None
    try:
        app = subprocess.Popen(
            [sys.executable, '-u', str(SCREENSHOT_APP), str(web_port), str(work)],
            cwd=str(SOURCE), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
        base = f'http://127.0.0.1:{web_port}/'
        assert wait_for(base, app), 'the made-up app did not start'
        url = base
        for _ in range(20):
            line = app.stdout.readline()
            if not line:
                break
            for word in line.split():
                if word.startswith('http://127.0.0.1:'):
                    url = word
                    break
            if url != base:
                break
        assert url != base, 'the made-up app did not print its token URL'
        edge = subprocess.Popen(
            [EDGE, '--headless=new', '--disable-gpu', '--no-first-run',
             f'--remote-debugging-port={dbg_port}', f'--user-data-dir={work / "edge"}', 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert wait_for(f'http://127.0.0.1:{dbg_port}/json/version', edge), 'headless Edge did not start'
        done = subprocess.run(
            [NODE, str(WALK), str(dbg_port), url],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
        out = (done.stdout or '') + (done.stderr or '')
        assert done.returncode == 0, out[-5000:]
        assert 'PAD WALK OK' in out, out[-4000:]
    finally:
        stop(edge)
        stop(app)
        if app is not None and app.stdout:
            app.stdout.close()
