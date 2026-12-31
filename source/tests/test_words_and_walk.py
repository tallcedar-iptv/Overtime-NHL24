"""08_words-and-walk: short sentences with nothing hidden, and the ten everyday tasks pressed through with a real mouse."""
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
HARNESS = pathlib.Path(__file__).with_name('press_walk_harness.mjs')
SCREENSHOT_APP = ROOT / 'tools' / 'screenshot_app.py'
NODE = shutil.which('node')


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


@pytest.mark.skipif(NODE is None or EDGE is None, reason='node or Microsoft Edge is not installed')
def test_the_ten_tasks_in_few_presses_with_every_label_readable(tmp_path):
    work = tmp_path / 'world'
    work.mkdir()
    web_port, dbg_port = free_port(), free_port()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    app = edge = None
    try:
        app = subprocess.Popen([sys.executable, '-u', str(SCREENSHOT_APP), str(web_port), str(work)], cwd=str(ROOT),
                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding='utf-8', errors='replace')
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
        edge = subprocess.Popen([EDGE, '--headless=new', '--disable-gpu', '--no-first-run',
                                 f'--remote-debugging-port={dbg_port}', f'--user-data-dir={work / "edge"}', 'about:blank'],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert wait_for(f'http://127.0.0.1:{dbg_port}/json/version', edge), 'headless Edge did not start'
        done = subprocess.run([NODE, str(HARNESS), str(dbg_port), url,
                               str(work / 'packages' / 'Demo roster pack.cimspkg')], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=180)
        out = (done.stdout or '') + (done.stderr or '')
        assert done.returncode == 0 and 'PRESS WALK OK' in out, out[-4000:]
    finally:
        stop(edge)
        stop(app)
        if app is not None and app.stdout:
            app.stdout.close()
