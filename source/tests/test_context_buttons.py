"""02_context-buttons: Ask why, Help me tune and Design with AI, only once the TallCedar terminal was set up.

The page tests draw the Tuner and a team's page in jsdom (tests/terminal_pages_harness.mjs; needs node and OT24_JSDOM). Without a
set-up terminal each page's HTML must be the same as before this feature: that page is the same file with this feature's change
to it taken back (git apply -R of the commit that added web/js/askai.js, or of the working tree while it is not committed).
"""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import jobwait
from overtime_roster.ai.terminal import launch as tlaunch
from overtime_roster.app import assistant_ctl as A
from test_terminal_start import GOOD_KEY, app, needs_all, service, terminal  # noqa: F401 (fixtures)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web' / 'js'
APP = ROOT / 'overtime_roster' / 'app'
HARNESS = Path(__file__).with_name('terminal_pages_harness.mjs')
NODE = shutil.which('node')
JSDOM = os.environ.get('OT24_JSDOM', '')
PAGES = ('tabs/suite-tuner.js', 'tabs/suite-team.js')
needs_jsdom = pytest.mark.skipif(NODE is None or not (Path(JSDOM) / 'node_modules' / 'jsdom').is_dir(),
                                 reason='node or jsdom is not here (set OT24_JSDOM)')
SET_UP = {'service': 'deepseek', 'model': 'deepseek-v4-pro', 'images': False}


def before(tmp_path):
    """web/js as it was before this feature, for the two pages it changes; None only without git or outside a git checkout.

    Inside a checkout a change that cannot be taken back fails, so the comparison never turns itself off."""
    git = shutil.which('git')
    if not git:
        return None
    run = lambda *a: subprocess.run([git, *a], cwd=WEB, capture_output=True, timeout=60).stdout     # noqa: E731 (bytes: CRLF stays)
    if run('rev-parse', '--is-inside-work-tree').strip() != b'true':
        return None
    added = run('log', '--diff-filter=A', '--format=%H', '--', 'askai.js').split()
    diff = run('diff', '--relative', f'{added[-1].decode()}^', added[-1].decode(), '--', *PAGES) if added else \
        run('diff', '--relative', 'HEAD', '--', *PAGES)
    assert diff, 'git gives no change of this feature to the two pages'
    copy = tmp_path / 'js'
    shutil.copytree(WEB, copy)
    shutil.copytree(WEB.parent / 'vendor', tmp_path / 'vendor')       # lib.js loads ../vendor
    (tmp_path / 'feature.diff').write_bytes(diff)
    done = subprocess.run([git, 'apply', '-R', '-p1', str(tmp_path / 'feature.diff')], cwd=copy, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, ('the change of this feature no longer comes off the pages: compare them another way, '
                                  'for example with the HTML from before kept as a file\n' + done.stderr)
    assert 'askai' not in ''.join((copy / p).read_text(encoding='utf-8') for p in PAGES)
    return copy


def harness(scenario, *more):
    out = subprocess.run([NODE, str(HARNESS), str(WEB), scenario, *map(str, more)], capture_output=True, text=True, timeout=180,
                         env={**os.environ, 'OT24_JSDOM': JSDOM})
    assert out.returncode == 0, out.stdout + out.stderr
    return out.stdout


@needs_jsdom
def test_without_a_set_up_terminal_the_pages_are_as_before(tmp_path):
    old = before(tmp_path)
    if old is None:
        pytest.skip('no git checkout here: the pages from before this feature cannot be had')
    assert 'OK off' in harness('off', old)


@needs_jsdom
def test_without_a_set_up_terminal_no_word_class_or_label_of_it_on_the_pages():
    assert 'OK off' in harness('off')


@needs_jsdom
def test_with_a_set_up_terminal_one_quiet_button_each():
    assert 'OK on' in harness('on')


def code(path):
    text = path.read_text(encoding='utf-8')
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    return '\n'.join(line.split('//')[0] if path.suffix == '.js' else line.split('#')[0] for line in text.splitlines())


def test_three_places_no_more():
    js = {p.relative_to(WEB).as_posix(): code(p) for p in WEB.rglob('*.js')}
    assert sorted(p for p, t in js.items() if '<${AskAI}' in t) == ['tabs/suite-team.js', 'tabs/suite-tuner.js']
    assert [t.count('<${AskAI}') for p, t in sorted(js.items()) if '<${AskAI}' in t] == [1, 1]
    assert sorted(p for p, t in js.items() if "'helper_ask'" in t) == ['askai.js']
    py = {p.name: code(p) for p in APP.glob('*.py')}
    assert sorted(n for n, t in py.items() if 'ask_crash(' in t) == ['assistant_ctl.py', 'launch.py']
    for words in ('Ask why', 'Help me tune', 'Design with AI'):      # the label, as code writes it
        found = [n for n, t in {**js, **py}.items() for q in (f"'{words}'", f'"{words}"', f'>{words}<') if q in t]
        assert len(found) == 1, (words, found)


# --- the slice and the call ------------------------------------------------------------------------------------------
def shown(ctl, name):
    return ctl.host.sources[name]()


def test_the_pages_get_one_fact_and_it_follows_the_set_up(monkeypatch):
    state = {'ready': None}
    monkeypatch.setattr(tlaunch, 'ready', lambda app_dir=None: state['ready'])
    ctl, api = app()
    assert shown(ctl, 'helper') == {'ready': False, 'downloaded': False}
    state['ready'] = dict(SET_UP)
    assert api.helper_look() == {'ready': True, 'downloaded': False}
    assert shown(ctl, 'helper') == {'ready': True, 'downloaded': False}
    state['ready'] = None
    api.assistant_open()                       # and after a Sign out, as Sign out looks again too
    assert shown(ctl, 'helper') == {'ready': False, 'downloaded': False}


def test_a_button_call_without_a_set_up_terminal_opens_nothing(monkeypatch):
    monkeypatch.setattr(tlaunch, 'ready', lambda app_dir=None: None)
    monkeypatch.setattr(tlaunch, 'start', lambda **k: pytest.fail('nothing may open'))
    ctl, api = app()
    api.helper_ask('tune')
    jobwait.settle(ctl)
    assert ctl.status['text'] == A.MSG_NOT_SET_UP


@pytest.fixture
def opened(monkeypatch):
    got = []
    monkeypatch.setattr(tlaunch, 'ready', lambda app_dir=None: dict(SET_UP))
    monkeypatch.setattr(tlaunch, 'start', lambda **k: got.append(k))
    return got


def test_help_me_tune_holds_the_changes_and_is_not_sent(opened):
    ctl, api = app()
    rows = [{'words': f'Setting {i}', 'value': i, 'game': 0} for i in range(14)]
    ctl.parts['tuner'].tuner = SimpleNamespace(
        view=lambda: {'state': 'ready', 'changed': 14, 'presets': [{'name': 'Heavier skating', 'on': True}, {'name': 'Off one', 'on': False}]},
        rows=lambda f: {'rows': rows} if f == {'changed': True} else {})
    api.helper_ask('tune')
    jobwait.settle(ctl)
    text = opened[0]['ask']
    assert text.startswith('Help me tune how NHL 24 plays, with the Tuner.')
    assert 'Setting 0: 0 (game 0); ' in text and 'Setting 11: 11' in text and 'Setting 12' not in text and 'and 2 more.' in text
    assert 'Presets on: Heavier skating.' in text and 'Off one' not in text
    assert text.endswith('What I want: '), 'the player finishes the sentence and presses Enter'


def test_design_with_ai_holds_the_team_its_colours_and_the_picked_picture(opened, monkeypatch):
    ctl, api = app()
    view = {'team': 7, 'teams': [{'id': 7, 'name': 'Halifax Mooseheads'}],
            'colours': [{'label': 'Home', 'colours': [{'label': 'Primary', 'value': '1D428A'}, {'label': 'Second', 'value': 'FFFFFF'}]}],
            'groups': [{'pictures': [{'key': 'p1', 'title': 'Primary logo', 'w': 512, 'h': 512}]}]}
    monkeypatch.setattr(ctl.parts['teams'], 'view', lambda: view)
    api.helper_ask('team', 'p1')
    api.helper_ask('team', 'not-a-picture')
    jobwait.settle(ctl)
    assert opened[0]['ask'] == ('Help me design a new look for Halifax Mooseheads in NHL 24.\nHome colours now: Primary #1D428A, Second #FFFFFF.\n'
                                'The picture I picked: Primary logo, 512 x 512 pixels.\nWhat I want: ')
    assert 'picked' not in opened[1]['ask']


# --- Ask why --------------------------------------------------------------------------------------------------------
NAME = 'Zoe Tremblay'


@pytest.fixture
def crashed(tmp_path, monkeypatch):
    """A build whose log holds what must not leave the PC: the home folder, a user and PC name, a game path, an e-mail, a key."""
    home = f'C:\\Users\\{NAME}'
    monkeypatch.setenv('USERNAME', NAME)
    monkeypatch.setattr('os.path.expanduser', lambda p: home if p == '~' else p)
    monkeypatch.setattr('platform.node', lambda: 'ZOES-GAMING-PC')
    log = tmp_path / 'user' / 'log' / 'shad_log.txt'
    log.parent.mkdir(parents=True)
    early = [f'[Loader] line {i}' for i in range(40)]
    late = [rf'[Kernel] <Error> could not open C:\Users\{NAME}\Games\NHL 24\game\eboot.bin',
            r'[Lib.Pad] pad found on \\ZOES-GAMING-PC\share\x.cfg',
            f'[Core] home {home}\\Saves\\roster.db, mail zoe@example.com, key sk-abcdefghijklmnop0000',
            '[Core] running on ZOES-GAMING-PC as ' + NAME,
            r'[Core] profile C:\Users\jsmith',                                      # another account, the folder at the end
            r'[Core] saves in C:\Users\Priya Natarajan\Documents\My Games\NHL\slot1.sav',
            r'[Core] cfg \\NAS\share\Users\mgagnon\pad.ini',
            r'[Core] share \\NAS\share\Users\mgagnon',
            r'[Core] sent by jsmith@corp.example.com from C:\Users\jsmith\OneDrive\a.txt',
            '[Render] Exception 0xC0000005 in vk_instance']
    log.write_text('\n'.join(early + late) + '\n', encoding='utf-8')
    build = SimpleNamespace(user_dir=str(tmp_path / 'user'), name='TallCedar-native 1.1.5')
    return build, log


def end(ctl, build, code=0xC0000005):
    ctl.parts['setup'].game._ended(build, code, 300, time.time() - 300)
    return ctl.shell.asking


def test_the_crash_question_is_as_before_without_a_set_up_terminal(crashed, monkeypatch):
    build, log = crashed
    monkeypatch.setattr(tlaunch, 'ready', lambda app_dir=None: None)
    ctl, _api = app()
    asked = end(ctl, build)
    assert asked['title'] == 'NHL 24 closed by itself'
    assert asked['buttons'] == [{'label': 'Open the log', 'answer': 'log', 'style': 'primary'}, {'label': 'OK', 'answer': 'ok', 'style': 'plain'}]
    assert 'Ask why' not in repr(asked)
    log.unlink()
    asked = end(ctl, build)
    assert [b['answer'] for b in asked['buttons']] == ['ok']


def test_ask_why_puts_the_end_of_the_log_without_names_and_paths_in_the_line(crashed, opened):
    build, _log = crashed
    ctl, _api = app()
    asked = end(ctl, build)
    assert [b['label'] for b in asked['buttons']] == ['Open the log', 'Ask why', 'OK']
    ctl.shell.answer(asked['id'], 'why')
    jobwait.settle(ctl)
    text = opened[0]['ask']
    assert text.startswith('NHL 24 closed after 5 minutes: it crashed (code 0xC0000005).\nGame: TallCedar-native 1.1.5.')
    assert text.endswith('Why did it close, and what can I try?')
    lines = text.split("The last lines of the game's log (names and paths taken out):\n")[1].splitlines()[:-1]
    assert len(lines) == A.LOG_LINES and lines[-1] == '[Render] Exception 0xC0000005 in vk_instance'
    assert '<path>/eboot.bin' in text and '<path>/x.cfg' in text and '<path>/roster.db' in text
    assert '<path>/slot1.sav' in text and '<path>/pad.ini' in text and '<path>/a.txt' in text
    assert 'profile <path>/<user>' in text and 'share <path>/<user>' in text
    for secret in (NAME, 'Zoe', 'ZOES-GAMING-PC', 'zoe@example.com', 'sk-abcdefghijklmnop0000', 'C:\\', '\\\\', 'Users', 'Games', 'NHL 24\\',
                   'jsmith', 'Priya', 'Natarajan', 'Documents', 'My Games', 'mgagnon', 'NAS', 'corp.example.com', 'OneDrive'):
        assert secret not in text, secret
    assert ctl.status['tone'] == 'good'


def test_ask_why_without_a_log_says_so(crashed, opened):
    build, log = crashed
    log.unlink()
    ctl, _api = app()
    asked = end(ctl, build)
    assert [b['label'] for b in asked['buttons']] == ['Ask why', 'OK']
    ctl.shell.answer(asked['id'], 'why')
    jobwait.settle(ctl)
    assert 'The game wrote no log this time.' in opened[0]['ask']


@needs_all
def test_the_question_is_in_the_terminals_line_not_sent_and_read_once(terminal, service):
    from overtime_roster.app import paths
    ctl, api = app()
    api.assistant_open()
    api.terminal_get()
    jobwait.settle(ctl)
    terminal(api, ctl, [['login', 'deepseek', GOOD_KEY], ['command', 'test']], service)
    assert api.helper_look() == {'ready': True, 'downloaded': True}
    said, end = terminal(api, ctl, [], service, press=lambda: api.helper_ask('tune'))
    assert end['editor'].startswith('Help me tune how NHL 24 plays') and end['editor'].endswith('What I want: ')
    assert said == ['Overtime wrote this question for you. Change it if you like, then press Enter to send it.']
    assert not (Path(paths.home_path()) / 'terminal' / 'ask.txt').exists(), 'read once'
    talk = Path(paths.home_path()) / 'terminal' / 'sessions' / 'talk.jsonl'
    assert 'Help me tune' not in talk.read_text(), 'nothing was sent'
    _said, end = terminal(api, ctl, [], service)            # Open, later: an empty line
    assert end['editor'] == ''
