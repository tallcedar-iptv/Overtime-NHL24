"""The second-look review fixes: footer/Square wording, Patch's Square Save, visible controls only, dialogs above the
frame, D-pad staying in an open dropdown, and rendered text contrast in all three themes."""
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
WEB = ROOT / 'overtime_roster' / 'web'
JS = WEB / 'js'
HARNESS = pathlib.Path(__file__).with_name('second_look_review_harness.mjs')
SCREENSHOT_APP = ROOT / 'tools' / 'screenshot_app.py'
NODE = shutil.which('node')


def read(p):
    return p.read_text(encoding='utf-8')


def test_footer_enter_hint_does_not_promise_square():
    shell = read(JS / 'shell.js')
    start = shell.index('export function HelpBar(')
    end = shell.index('// everything the program said', start)
    bar = shell[start:end]
    assert 'k="Enter"' in bar
    assert 'k="SQUARE"' not in bar
    inv = read(ROOT / 'docs' / 'UI-INVENTORY.md')
    assert 'Square also applies' not in inv
    assert 'Lines pinned footer Apply (white, Square)' not in inv
    assert 'Strategy pinned footer Apply (white, Square)' not in inv
    assert 'Bottom bar key hint (Square / Enter)' not in inv


def test_patch_save_row_is_marked_for_square():
    patch = read(JS / 'tabs' / 'patch.js')
    start = patch.index('function SaveRow(')
    end = patch.index('function Banner(', start)
    row = patch[start:end]
    assert 'data-pad-square' in row
    assert "onClick=${saveRoster}" in row


def test_dialog_layers_above_the_frame_and_raised_blocks_are_dark():
    look = read(WEB / 'css' / 'look.css')
    assert '.modal-back {' in look
    # the dialog veil must sit above the header/page bar/shelf/dropdown panels
    start = look.index('.modal-back {')
    rule = look[start:look.index('}', start)]
    assert 'z-index: 80' in rule or 'z-index: 90' in rule
    assert 'rgba(0, 0, 0, .20)' in look or 'rgba(0, 0, 0, .24)' in look
    assert 'rgba(255, 255, 255, .24)' not in look
    import re
    assert not re.search(r'(?<![-\w])color:\s*rgba\(255, 255, 255, \.', look)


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


@pytest.mark.skipif(NODE is None or EDGE is None, reason='node or Microsoft Edge is not installed')
def test_second_look_review_in_the_made_up_app(tmp_path):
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
            [NODE, str(HARNESS), str(dbg_port), url],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
        out = (done.stdout or '') + (done.stderr or '')
        assert done.returncode == 0, out[-6000:]
        assert 'SECOND LOOK REVIEW OK' in out, out[-4000:]
    finally:
        stop(edge)
        stop(app)
        if app is not None and app.stdout:
            app.stdout.close()
