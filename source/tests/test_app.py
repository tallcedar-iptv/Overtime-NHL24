"""The app as a whole: the page and Python agree on names, it stays in its own folder, and starting it uses no network."""
import os
import pathlib
import re
import subprocess
import sys
import zipfile

import pytest

from overtime_roster.app import launch, logs_ctl, paths, procs, registry
from overtime_roster.window import api as A, main as app_main

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'
PAGE = {p: p.read_text(encoding='utf-8') for p in sorted((WEB / 'js').rglob('*.js'))}
GONE = re.compile('puck ?' 'peak|shad' 'net|lob' 'by|multi' 'player|face' 'off|blue' 'line|dis' 'cord|cof' 'fee', re.I)


def test_every_call_and_slice_the_page_uses_exists():
    calls = {m for text in PAGE.values() for m in re.findall(r"\bcall\('(\w+)'", text)}
    assert calls - A.EXPOSED - {'setup_play'} == set()      # setup_play: launch.play_state keeps its button off so far
    slices = {m for text in PAGE.values() for m in re.findall(r"\buseSlice\('(\w+)'", text)}
    assert slices and slices - set(registry.slices()) == set()


def test_the_page_and_python_have_the_same_tabs():
    ids = re.findall(r"\{ id: '(\w+)', label:", PAGE[WEB / 'js' / 'main.js'])
    assert ids == ['home', 'setup', 'patch', 'roster', 'lines', 'strategy', 'mods', 'suite'] == list(app_main.TABS)
    assert {cls.TAB for _k, cls in registry.part_classes() if cls.TAB} == set(ids) - {'home'}


def test_nothing_of_the_online_game_is_left():
    """Outside the credits and the parts that are not ours (vendor, fonts, the Roster Tool's own names)."""
    bad = []
    # The explicit user-triggered Center Ice fetch names its allow-listed site only in these two files. The Tuner sorts the
    # game's settings by hockey words, the puck drop among them.
    fetch_files = {'overtime_roster/app/centerice_net.py', 'overtime_roster/app/tuner.py', 'overtime_roster/app/tuner_words.py',
                   'overtime_roster/web/js/tabs/suite-centerice.js'}
    for folder in ('overtime_roster', 'packaging'):
        for p in (ROOT / folder).rglob('*'):
            if p.suffix in ('.py', '.js', '.css', '.html', '.ps1') and 'vendor' not in p.parts:
                rel = str(p.relative_to(ROOT)).replace('\\', '/')
                for n, line in enumerate(p.read_text(encoding='utf-8').splitlines(), 1):
                    check = line
                    if rel in fetch_files:
                        check = re.sub(r'faceoff', '', check, flags=re.I)
                    if GONE.search(check):
                        bad.append(f'{rel}:{n}: {line.strip()[:90]}')
    # the game's own words: a site's name, and a setting of shadPS4
    bad = [b for b in bad if not re.search(r'dailyface' r'off|daily face' r'off|dis' r'cord_rpc', b, re.I)]
    assert bad == []


def test_its_folder_is_its_own(monkeypatch, tmp_path):
    monkeypatch.delenv('OT24_APP_DIR')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    assert paths.app_home() == str(tmp_path / 'OvertimeNHL24')


AUDIT = """
import sys
sys.addaudithook(lambda event, args: event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto', 'urllib.Request')
                 and print('NETWORK', event, args[1:] if event.startswith('socket') else args, flush=True))
from overtime_roster.window import main
import time
host, ctl, api = main.build()
api.ready()
for tab in main.TABS:
    api.tab(tab)
time.sleep(1.5)
print('SLICES', len(host.first()['slices']))
"""


def test_starting_and_looking_at_every_tab_uses_no_network(two_builds):
    done = subprocess.run([sys.executable, '-c', AUDIT], capture_output=True, text=True, cwd=ROOT, timeout=60,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    assert done.returncode == 0, done.stderr
    assert 'NETWORK' not in done.stdout and f'SLICES {len(registry.slices())}' in done.stdout


def test_play_says_why_it_is_off(monkeypatch):
    monkeypatch.setattr(procs, 'game_pids', lambda: [])     # an nhl24.exe elsewhere on the PC must not change the text
    _host, ctl, _api = app_main.build(reopen=False)
    state = launch.play_state(ctl)
    assert not state['can'] and state['why'] == 'No NHL 24 build was found on this PC.'


def test_an_unexpected_error_answers_the_page_and_is_written_down(monkeypatch):
    _host, ctl, api = app_main.build(reopen=False)
    monkeypatch.setitem(ctl.calls, 'rail_step', lambda by: 1 / 0)
    assert 'Something went wrong' in api.rail_step(1)['error']
    text = pathlib.Path(paths.app_dir('logs', 'error.log')).read_text(encoding='utf-8')
    assert 'ZeroDivisionError' in text and 'Build:    (none found)' in text


def test_open_path_never_starts_a_program(two_builds):
    host, _ctl, api = app_main.build(reopen=False)
    opened = []
    host.open_path = opened.append
    assert 'error' in api.open_path(str(two_builds[0] / 'nhl24.exe')) and opened == []
    api.open_path('build')
    api.open_path(str(two_builds[1]))
    assert opened == [str(two_builds[0]), str(two_builds[1])]
    assert 'error' in api.open_link('https://example.com')


def test_the_log_zip_holds_no_names(two_builds, tmp_path, monkeypatch):
    home = os.path.expanduser('~')
    monkeypatch.setenv('USERNAME', 'Gretzky99')
    log = two_builds[0] / 'user' / 'log'
    log.mkdir()
    (log / 'shad_log.txt').write_text(f'{home}\\game by Gretzky99 at 81.2.69.142, me@example.com, v1.0.2\n', encoding='utf-8')
    (log / 'crash_1.dmp').write_bytes(b'memory')
    (two_builds[0] / 'user' / 'config.json').write_text('{"dir": "%s"}' % home.replace('\\', '\\\\'), encoding='utf-8')
    _host, ctl, api = app_main.build(reopen=False)
    part = ctl.parts['logs']
    part.downloads = str(tmp_path / 'out')
    api.logs_open()
    ids = [f['id'] for f in part.view()['files']]
    assert 'hilals-shad_log.txt' in ids and not any('dmp' in i for i in ids)
    api.logs_zip(ids)
    part.thread.join(10)
    assert part.view()['error'] == ''
    with zipfile.ZipFile(part.view()['zip']) as z:
        assert z.read('hilals-shad_log.txt').decode().strip() == '<home>\\game by <user> at <ip>, <email>, v1.0.2'
        assert home.lower() not in b''.join(z.read(n) for n in z.namelist()).decode().lower()
        assert z.read('hilals-config.json') == b'{"dir": "<home>"}'


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows only')
def test_running_programs_are_listed_and_the_game_by_its_name(monkeypatch):
    mine = dict(procs.processes())
    assert mine[os.getpid()].lower().startswith('python')
    monkeypatch.setattr(procs, 'processes', lambda: [(7, 'NHL24.exe'), (8, 'launcher.exe')])
    assert procs.game_pids() == [7] and procs.game_running()


def test_the_zip_keeps_the_start_and_the_end_of_a_long_log(tmp_path, monkeypatch):
    monkeypatch.setattr(logs_ctl, 'MOST', 100)
    monkeypatch.setattr(logs_ctl, 'HEAD', 10)
    (tmp_path / 'long.log').write_bytes(b'A' * 10 + b'B' * 500 + b'C' * 90)
    text = logs_ctl.read_log(str(tmp_path / 'long.log'))
    assert text.startswith('A' * 10 + '\n') and text.endswith('\n' + 'C' * 90) and 'B' not in text
