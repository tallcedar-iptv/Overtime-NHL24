"""The 0.2.0 team workspace: the same team pick for Roster, Lines, Strategy and Franchise, the card's common fields
first and rare fields/tools behind folds and More, one quiet change bar with Save and Undo, no sideways scroll at
940x640, and typing that never loses a letter."""
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
JS = WEB / 'js'
TABS = JS / 'tabs'
NODE = shutil.which('node')
HARNESS = pathlib.Path(__file__).with_name('team_harness.mjs')
SCREENSHOT_APP = ROOT / 'tools' / 'screenshot_app.py'


def read(name):
    return (TABS / name).read_text(encoding='utf-8')


def test_card_puts_common_fields_first_and_rare_fields_in_folds():
    card = read('roster-card.js')
    assert 'const COMMON' in card and 'const EXTRA' in card
    assert card.index('ro-common') < card.index('class="ro-fold ro-biofold')
    for needle in ('ro-fold', 'ro-rfold', 'ro-xfold', '<summary>', 'EXTRA.some((k) => problems[k])', 'bad.length > 0',
                   'problems.gold || problems.silver'):
        assert needle in card, needle
    # no field was dropped: every key is still a row/input
    for key in ('first', 'last', 'number', 'position', 'hand', 'letter', 'birth', 'height', 'weight', 'type', 'role',
                'potential', 'overall', 'gold', 'silver'):
        assert f"'{key}'" in card or f'"{key}"' in card or f'key={key}' in card or key in card, key


def test_rare_tools_sit_only_in_the_top_strip_more():
    roster = read('roster.js')
    # New player is an inventory keep: it stays on the Roster page, beside the search and scope
    assert 'className="ro-new-btn"' in roster and 'New player...' in roster
    assert "title=\"Make a new player for any club or the free agents\"" in roster
    for label in ('Check roster...', 'Utah colours', 'Export to spreadsheet', 'Import spreadsheet'):
        assert label in roster, label
    start = roster.index('const more =')
    end = roster.index("useRegisterMore('roster'", start)
    assert 'New player...' not in roster[start:end]
    assert "call('roster_utah_colours')" in roster and 'useRegisterMore' in roster
    for gone in ('ro-checks-btn', 'ro-check-btn', 'ro-utah-btn', 'ro-sheet-btn', 'SheetsButtons'):
        assert gone not in roster, gone
    lines = read('lines.js')
    for label in ('Repair lines', 'Fill from Daily Faceoff', 'Take back my lines'):
        assert label in lines, label
    assert "useRegisterMore('lines'" in lines and 'lines_deal' in lines and 'lines_repair' in lines
    strategy = read('strategy.js')
    assert "useRegisterMore('strategy'" in strategy and 'strategy_hidden' in strategy and 'strategy_undo' in strategy
    assert 'checkbox' not in strategy.lower() or 'Checkbox' not in strategy
    # the inventory's dropped hints/foot notes are gone
    assert 'ln-hint' not in lines and 'ln-foot-note' not in lines and 'st-foot-note' not in strategy
    franchise = read('roster-franchise.js')
    assert 'franchise_export' in franchise and 'exportCsv' in franchise and 'franchise_pick_club' in franchise


def test_franchise_follows_the_one_rail_pick_and_keeps_it_visible():
    css = (WEB / 'css' / 'tabs' / 'roster.css').read_text(encoding='utf-8')
    assert '.teamstage.fr-mode .rail' not in css and '.teamstage.fr-mode { grid-template-columns' not in css
    js = read('roster-franchise.js')
    assert "useSlice('rail')" in js and "call('franchise_pick_club'" in js
    main = (JS / 'main.js').read_text(encoding='utf-8')
    assert 'fr-mode' in main
    contract = (ROOT / 'docs' / 'CONTRACT.md').read_text(encoding='utf-8')
    assert 'The team workspace' in contract and 'franchise_pick_club' in contract and 'ro-fold' in contract


def test_one_quiet_change_bar_has_save_undo_and_moves_mode_into_my_edits():
    bar = (JS / 'savebar.js').read_text(encoding='utf-8')
    assert 'useCardDraft' in bar and 'setCardDraft' in bar
    assert 'Everything saved' in bar and 'not saved yet' in bar
    assert "call('edits_undo')" in bar and 'class="btn primary go"' in bar
    # mode/name live in EditsWindow, not in the bar
    start = bar.index('export function SaveBar')
    end = bar.index('export function EditsWindow')
    assert 'save_mode' not in bar[start:end] and 'save_name' not in bar[start:end]
    assert 'save_mode' in bar[end:] and 'save_name' in bar[end:]
    roster = read('roster.js')
    assert 'setCardDraft' in roster and 'cardDraft.current' not in roster


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_echo_keeps_fast_typing_when_old_answers_arrive_late():
    text = (JS / 'echo.js').read_text(encoding='utf-8')
    code = '\n'.join(line for line in text.splitlines() if not line.strip().startswith('//')).replace('export ', '')
    script = r'''
let shown = '';
const pending = [];
const box = echo({ text: '', show: (t) => { shown = t; }, send: (t) => new Promise((res) => pending.push([t, res])), delay: 10, quiet: 40, late: 60 });
for (const ch of 'Vance') box.type((shown + ch).slice(-10));
if (shown !== 'Vance') throw new Error('typed text lost: ' + shown);
await new Promise((r) => setTimeout(r, 30));
if (pending.length !== 1) throw new Error('one send for the fast typing: ' + pending.length);
box.type('Vance Jr');
await new Promise((r) => setTimeout(r, 30));
if (pending.length !== 2) throw new Error('second send: ' + pending.length);
// the first (older) answer comes back after the newer typing: it must not overwrite the box
pending[0][1]();
await new Promise((r) => setTimeout(r, 5));
if (shown !== 'Vance Jr') throw new Error('old answer overwrote the text: ' + shown);
box.python('Vance');
if (shown !== 'Vance Jr') throw new Error('server text overwrote typing: ' + shown);
pending[1][1]();
await new Promise((r) => setTimeout(r, 80));
box.python('Vance Jr');
if (shown !== 'Vance Jr') throw new Error('final text: ' + shown);
console.log('OK');
'''
    done = subprocess.run([NODE, '--input-type=module', '-'], input=code + script, capture_output=True, text=True,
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


@pytest.mark.skipif(NODE is None or EDGE is None, reason='node or Microsoft Edge is not installed')
def test_team_pages_in_a_browser(tmp_path):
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
        assert 'TEAM OK' in out, out[-3000:]
    finally:
        _stop(edge)
        _stop(app)
        if app is not None and app.stdout:
            app.stdout.close()
