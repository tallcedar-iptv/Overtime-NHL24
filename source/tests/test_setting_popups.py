"""Settings' long notes are popups: what is on the page, and what Options does on a setting and elsewhere."""
import os
import subprocess
import sys

import pytest

import test_setup_redesign as T

HARNESS = T.pathlib.Path(__file__).with_name('popup_harness.mjs')


@pytest.mark.skipif(T.NODE is None or T.EDGE is None, reason='node or Microsoft Edge is not installed')
def test_setting_notes_are_popups(tmp_path):
    work = tmp_path / 'world'
    work.mkdir()
    web_port, dbg_port = T._free_port(), T._free_port()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    app = edge = None
    try:
        app = subprocess.Popen([sys.executable, '-u', str(T.SCREENSHOT_APP), str(web_port), str(work)], cwd=str(T.ROOT),
                               env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding='utf-8', errors='replace')
        assert T._wait(f'http://127.0.0.1:{web_port}/', app), 'the made-up app did not start'
        url = ''
        for _ in range(20):
            url = next((w for w in app.stdout.readline().split() if w.startswith('http://127.0.0.1:')), '')
            if url:
                break
        assert url, 'the made-up app did not print its token URL'
        edge = subprocess.Popen([T.EDGE, '--headless=new', '--disable-gpu', '--no-first-run',
                                 f'--remote-debugging-port={dbg_port}', f'--user-data-dir={work / "edge"}', 'about:blank'],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert T._wait(f'http://127.0.0.1:{dbg_port}/json/version', edge), 'headless Edge did not start'
        done = subprocess.run([T.NODE, str(HARNESS), str(dbg_port), url], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=120)
        out = (done.stdout or '') + (done.stderr or '')
        assert done.returncode == 0 and 'POPUPS OK' in out, out[-3000:]
    finally:
        T._stop(edge)
        T._stop(app)
        if app is not None and app.stdout:
            app.stdout.close()
