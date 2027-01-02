"""Settings on the 0.2.0 page: each setting has a best value for this PC (`recommended`), and the pure rules decide
when a row says Recommended, when its old note stays hidden, and which actions sit behind More."""
import dataclasses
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

from overtime_roster.app import builds as B, configfile, emusettings as E
from setup_kit import install

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULES = ROOT / 'overtime_roster' / 'web' / 'js' / 'setup-rules.js'
NODE = shutil.which('node')
HARNESS = pathlib.Path(__file__).with_name('setup_patch_harness.mjs')
SCREENSHOT_APP = ROOT / 'tools' / 'screenshot_app.py'

DIALS = ('GPU.vblank_frequency', 'dlss', 'pro')
FRAME_GEN_DLLS = ('sl.interposer.dll', 'sl.common.dll', 'sl.dlss_g.dll', 'nvngx_dlssg.dll', 'sl.reflex.dll', 'sl.pcl.dll')
RTX = {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True}
RADEON = {'name': 'Radeon RX 7800', 'rtx': 0, 'dlss': False}
SMALL = {'w': 1920, 'h': 1080, 'work_w': 1920, 'work_h': 1010}
BIG = {'w': 2560, 'h': 1440, 'work_w': 2560, 'work_h': 1400}
FOUR_K = {'w': 3840, 'h': 2400, 'work_w': 3840, 'work_h': 2304}


def build(tmp_path, ident):
    return B.read(str(install(tmp_path / 'b' / 'v1.0.2' if ident != 'hajdeo' else tmp_path / 'b' / 'v0.9.5', ident)), ident)


def test_recommended_has_a_best_value_for_this_pc(tmp_path):
    b = build(tmp_path, 'hilals')
    c = E.card(b, SMALL, RTX)
    rec = c['recommended']
    assert rec['size'] == '1920x1080' and rec['mode'] == 'borderless'
    assert rec['upscaler'] == 'dlss' and rec['quality'] == 0
    assert rec['fps'] == 60 and rec['lod'] == 0.0 and rec['aniso'] is True
    assert rec['stretch'] is False and rec['pro'] is False
    big = E.card(b, BIG, RTX)
    assert big['recommended']['size'] == '2560x1440' and big['recommended']['quality'] == 1
    rad = E.card(b, SMALL, RADEON)
    assert rad['recommended']['upscaler'] == 'fsr'
    assert 'quality' not in rad['recommended']
    # the build without DLSS / FPS still gets a best value for what it has
    haj = E.card(build(tmp_path, 'hajdeo'), SMALL, RTX)
    assert haj['recommended']['upscaler'] == 'fsr'
    assert 'fps' not in haj['recommended'] and 'quality' not in haj['recommended']
    assert E.card(b, None, RTX)['recommended']['size'] == '1920x1080'
    # a file that cannot be read has no best values either
    bad = tmp_path / 'bad.json'
    bad.write_text('{not json', encoding='utf-8')
    assert E.card(dataclasses.replace(b, config=str(bad)), SMALL, RTX).get('recommended') is None


def test_a_4k_screen_on_a_small_card_gets_a_1080p_window(tmp_path):
    b = build(tmp_path, 'hilals')
    E.save(b, {'mode': 'borderless'}, E.card(b, FOUR_K, RTX)['rev'])
    c = E.card(b, FOUR_K, RTX, 8)
    assert (c['recommended']['size'], c['recommended']['mode'], c['recommended']['quality']) == ('1920x1080', 'window', 0)
    assert E.HEAVY_SCREEN in c['size_note'] and c['size_tone'] == 'info'
    for screen, gb in ((FOUR_K, 12), (FOUR_K, 0), (BIG, 8), (SMALL, 8), (None, 8)):     # a bigger or unknown card, a smaller screen
        c = E.card(b, screen, RTX, gb)
        assert c['recommended']['mode'] == 'borderless' and E.HEAVY_SCREEN not in c['size_note']
    E.save(b, {'mode': 'window', 'size': '1920x1080'}, c['rev'])
    assert E.card(b, FOUR_K, RTX, 8)['size_note'] == ''


def test_frame_generation_is_never_recommended(tmp_path, monkeypatch):
    root = install(tmp_path / 'b' / 'v1.0.2', B.VRAM)
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6' if str(path).startswith(str(root)) else '1.1.5')
    b = B.read(str(root), B.VRAM)
    cfg = E.read(b)
    cfg.setdefault('GPU', {})['frame_gen'] = 'dlss'
    configfile.write(b, b.config, E.dump(cfg), configfile.load(b.config)[1])
    c = E.card(b, SMALL, RTX)
    assert c['frame_gen'] is True and 'frame_gen' not in c['recommended']


SCRIPT = r'''
const must = (ok, why) => { if (!ok) throw new Error(why); };
const card = { recommended: { size: '1920x1080', mode: 'borderless', upscaler: 'dlss', quality: 0,
  fps: 60, lod: 0, aniso: true, stretch: false, pro: false, frame_gen: true } };
const labels = { size: '1920p', upscaler: 'DLSS' };
let r = recommendation(card, 'size', '1920x1080', labels.size);
must(r && r.same && r.chip === 'Recommended' && !r.hint, 'matching row says Recommended');
r = recommendation(card, 'size', '2560x1440', labels.size);
must(r && !r.same && !r.chip && r.hint === 'Recommended: 1920p', 'other value shows what is best');
must(recommendation(card, 'vsync', true) === null, 'a setting with no best value has no mark');
r = recommendation(card, 'aniso', true, '16x');
must(r && r.same, 'switch matches');
r = recommendation(card, 'lod', 0, 'Standard');
must(r && r.same, '0 matches 0.0');
must(recommendation({}, 'size', '1920x1080') === null, 'no recommended map, no mark');

// a row at its best value shows no line below; a caution or a wrong value still does
must(rowNote(card, 'size', '1920x1080', 'The game draws at 1920 x 1080.', '') === null, 'no paragraph at recommended');
must(rowNote(card, 'frame_gen', true, 'V-Sync goes off.', '') === null, 'no paragraph at recommended frame gen');
must(rowNote(card, 'size', '2560x1440', 'A larger size costs a little.', '') !== null, 'line shows off recommended');
r = rowNote(card, 'size', '2560x1440', 'Larger than your screen.', 'caution');
must(r && r.tone === 'caution' && r.text.includes('Larger'), 'caution always shows');
must(rowNote({}, 'size', '3840x2160', 'Old note.', '') !== null, 'no recommendation keeps its old note');
must(!rowNote(card, 'size', '1920x1080', '', '') && !rowNote(card, 'size', '2560x1440', '', ''), 'empty note is none');
must(quietShown('caution', 'Larger than screen') && !quietShown('', '') && !quietShown('info', 'Ready to play.'), 'quiet rule');

const ids = GROUPS.map((g) => g.id);
must(JSON.stringify(ids) === JSON.stringify(['game', 'picture', 'performance', 'controllers', 'app']), 'five groups in order');
must(JSON.stringify(GROUPS.map((g) => g.label)) === JSON.stringify(['Game', 'Picture', 'Performance', 'Controllers', 'App']), 'group labels');
const more = moreItems('game').map((x) => x.id);
must(more.includes('utah-restore') && more.includes('utah-check') && !more.includes('find-game'), 'Game more items');
must(moreItems('picture').length === 0, 'Picture has no more items');
must(moreItems('controllers').map((x) => x.id).includes('pad-colours'), 'Controllers more items');
must(moreItems('app').map((x) => x.id).includes('roster-folder') && moreItems('app').map((x) => x.id).includes('roster-copy'), 'App more items');
const all = GROUPS.flatMap((g) => g.rows);
for (const want of ['game-folder', 'find-game', 'build', 'set-up-build', 'utah', 'game-settings',
  'size', 'mode', 'vsync', 'upscaler', 'quality', 'sharpness', 'textures', '16x', 'stretch',
  'memory-fix', 'fps', 'frame_gen', 'pro', 'overlay', 'overlay-view', 'overlay-fps',
  'controllers', 'keyboard', 'battery', 'rosters', 'franchise', 'hide-play']) {
  must(all.some((x) => x.id === want), 'missing row ' + want);
}
console.log('OK');
'''


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_setup_rules():
    text = RULES.read_text(encoding='utf-8')
    code = '\n'.join(line for line in text.splitlines() if not line.strip().startswith('//')).replace('export ', '')
    done = subprocess.run([NODE, '--input-type=module', '-'], input=code + SCRIPT, capture_output=True, text=True,
                          encoding='utf-8', timeout=60)
    assert done.returncode == 0 and done.stdout.strip() == 'OK', done.stderr or done.stdout


def _edge():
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


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def _wait(url, proc, seconds=40):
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


def _stop(proc):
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


EDGE = _edge()
pytestmark = pytest.mark.skipif(NODE is None, reason='node is not installed')


@pytest.mark.skipif(EDGE is None, reason='Microsoft Edge is not installed')
def test_settings_and_patch_pages_in_a_browser(tmp_path):
    work = tmp_path / 'world'
    work.mkdir()
    web_port, dbg_port = _free_port(), _free_port()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    app = edge = None
    try:
        app = subprocess.Popen(
            [sys.executable, '-u', str(SCREENSHOT_APP), str(web_port), str(work)],
            cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
        base = f'http://127.0.0.1:{web_port}/'
        assert _wait(base, app), 'the made-up app did not start'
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
        assert _wait(f'http://127.0.0.1:{dbg_port}/json/version', edge), 'headless Edge did not start'
        done = subprocess.run(
            [NODE, str(HARNESS), str(dbg_port), url],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=240)
        out = (done.stdout or '') + (done.stderr or '')
        assert done.returncode == 0, out[-4000:]
        assert 'SETUP PATCH OK' in out, out[-3000:]
    finally:
        _stop(edge)
        _stop(app)
        if app is not None and app.stdout:
            app.stdout.close()
