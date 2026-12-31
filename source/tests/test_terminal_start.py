"""01_easy-start: from nothing to a working TallCedar terminal, with a made-up pi (tests/fake_pi.mjs) and a made-up AI service on
127.0.0.1. No real pi, no real key, no internet.

The run with the terminal's real extension needs node and the TallCedar-Terminal-Skills repository: beside this one as
overtime-ai-skills, or named by OT24_SKILLS. Without them those tests skip.
"""
import hashlib
import http.server
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest

import jobwait
from overtime_roster.ai.terminal import fetch, launch, pack
from overtime_roster.app import paths
from overtime_roster.app.controller import Controller
from overtime_roster.window.api import Api
from overtime_roster.window.host import WebHost

NODE = shutil.which('node')
FAKE_PI = Path(__file__).with_name('fake_pi.mjs')
SKILLS = Path(os.environ['OT24_SKILLS']) if os.environ.get('OT24_SKILLS') else next(
    (p for d in Path(__file__).resolve().parents for p in (d / 'overtime-ai-skills', d / 'repos' / 'overtime-ai-skills')
     if (p / 'terminal').is_dir()), None)
FALSE_KEY = 'sk-test-0000-FAKE-KEY'          # the made-up service refuses it
GOOD_KEY = 'sk-test-1111-FAKE-OK'            # made up too; the made-up service takes it
OTHER_KEY = 'sk-test-2222-FAKE-OTHER'
needs_all = pytest.mark.skipif(not NODE or not SKILLS or not (SKILLS / 'terminal' / 'extension' / 'tallcedar.ts').is_file(),
                               reason='node or the skills repository is not here (OT24_SKILLS)')

# Every file Overtime itself opens for reading or writing, while the flag is up. Node (the made-up pi) is another process.
OPENED = []
WATCH = threading.Event()


def _audit(event, args):
    if WATCH.is_set() and event == 'open' and args and isinstance(args[0], (str, bytes, os.PathLike)):
        OPENED.append(os.fsdecode(args[0]))


sys.addaudithook(_audit)


# --- pi's version, with a made-up pi program --------------------------------------------------------------------
@pytest.mark.skipif(not NODE, reason='node is not here')
@pytest.mark.parametrize('version, says', [
    ('1.10.4', 'pi 1.10.4 is too old for the TallCedar terminal. It needs 1.11.0 or newer.'),
    ('none', 'pi did not say which version it is.'),
])
def test_a_pi_that_cannot_be_used_is_said_in_one_sentence(monkeypatch, version, says):
    monkeypatch.setenv('FAKE_PI_VERSION', version)
    with pytest.raises(launch.TerminalError) as e:
        launch.check_pi(pi=[NODE, str(FAKE_PI)])
    assert str(e.value).startswith(says)


@pytest.mark.skipif(not NODE, reason='node is not here')
def test_a_tried_pi_has_no_note_and_a_newer_one_a_quiet_one(monkeypatch):
    for v, note in (('1.11.0', ''), ('1.12.0', ''), ('1.11.7', ''),
                    ('1.13.0', 'pi 1.13.0 is newer than the ones the TallCedar terminal was tried with (1.11.0 and 1.12.0).')):
        monkeypatch.setenv('FAKE_PI_VERSION', v)
        _pi, got = launch.check_pi(pi=[NODE, str(FAKE_PI)])
        assert launch.tried(got) == note


def test_pis_version_is_asked_without_pis_own_check_for_a_newer_one():
    got = {}

    def run(cmd, **kw):
        got.update(kw)
        return subprocess.CompletedProcess(cmd, 0, '1.11.0\n', '')
    launch.check_pi(pi=['pi'], run=run)
    assert got['env']['PI_SKIP_VERSION_CHECK'] == '1', 'the same as when the terminal starts'


def test_the_window_opens_before_pi_has_said_its_version(monkeypatch):
    gate = threading.Event()

    def slow(pi=None, run=None):
        gate.wait(10)
        return ['node', 'pi'], (1, 11, 0)
    monkeypatch.setattr(launch, 'check_pi', slow)
    ctl, api = app()
    started = time.monotonic()
    api.assistant_open()
    api.terminal_pi_check()
    assert time.monotonic() - started < 2, 'pi --version does not hold up the window'
    assert shown(ctl)['open'] and shown(ctl)['pi']['state'] == 'looking'
    gate.set()
    jobwait.settle(ctl)
    assert shown(ctl)['pi']['state'] == 'ok'


def test_the_pi_that_get_pi_installed_comes_first(tmp_path, monkeypatch):
    cli = launch._cli(launch.folders(str(tmp_path))['pi'])
    cli.parent.mkdir(parents=True)
    cli.write_text('x')
    monkeypatch.setattr(launch.shutil, 'which', lambda name: '/usr/bin/node' if name == 'node' else None)
    assert launch.find_pi(str(tmp_path)) == ['/usr/bin/node', str(cli)]


# --- Get pi: only after the press, from npm, into Overtime's folder ------------------------------------------------
def app(disk=False):
    host = WebHost(disk=disk)
    ctl = Controller(host, reopen=False)
    jobwait.settle(ctl)
    return ctl, Api(ctl, host)


def shown(ctl, name='assistant'):
    return ctl.host.sources[name]()


@pytest.fixture
def npm(tmp_path, monkeypatch):
    """A made-up Node.js with npm: records each command, and puts pi's script where npm would."""
    node = tmp_path / 'node' / 'node'
    cli = node.parent / 'node_modules' / 'npm' / 'bin' / 'npm-cli.js'
    cli.parent.mkdir(parents=True)
    node.write_text('')
    cli.write_text('')
    ran = []
    real = launch.shutil.which
    monkeypatch.setattr(launch.shutil, 'which', lambda name: str(node) if name == 'node' else real(name))

    def run(cmd, **kw):
        ran.append(cmd)
        if run.fail:
            return subprocess.CompletedProcess(cmd, 1, '', run.fail)
        made = launch._cli(Path(cmd[cmd.index('--prefix') + 1]))
        made.parent.mkdir(parents=True, exist_ok=True)
        made.write_text('// pi')
        return subprocess.CompletedProcess(cmd, 0, '', '')
    run.fail = ''
    real_install = launch.install_pi
    monkeypatch.setattr(launch, 'install_pi', lambda app_dir=None, run_=None: real_install(app_dir, run=run))

    def check(pi=None, run=None):           # pi is there once npm put it in Overtime's folder
        if not launch._cli(launch.folders()['pi']).is_file():
            raise launch.TerminalError(f'The TallCedar terminal needs pi, a free program. Install Node.js, then run: {launch.GET_PI}')
        return [str(node), 'x'], (1, 11, 0)
    monkeypatch.setattr(launch, 'check_pi', check)
    return ran, run, node, cli


def test_get_pi_installs_only_after_the_press(npm):
    ran, _run, node, cli = npm
    ctl, api = app()
    api.assistant_open()
    jobwait.settle(ctl)                   # pi --version runs on a thread of its own
    assert ran == [] and shown(ctl)['pi']['state'] == 'missing' and shown(ctl)['pi']['can']
    api.terminal_pi()
    jobwait.settle(ctl)
    at = Path(paths.home_path()) / 'terminal' / 'pi'
    assert ran == [[str(node), str(cli), 'install', '--prefix', str(at), '--no-audit', '--no-fund', '--loglevel=error',
                    '@earendil-works/pi-coding-agent@1.11.0']]
    assert shown(ctl)['state'] == 'good' and shown(ctl)['pi']['state'] == 'ok'


def test_get_pi_without_internet_says_so_and_changes_nothing_else(npm):
    ran, run, _node, _cli = npm
    run.fail = 'npm ERR! code ENOTFOUND\nnpm ERR! network request to the registry failed'
    ctl, api = app()
    api.assistant_open()
    api.terminal_pi()
    jobwait.settle(ctl)
    assert len(ran) == 1 and shown(ctl)['state'] == 'bad' and shown(ctl)['text'] == launch.MSG_OFFLINE
    assert shown(ctl)['pi']['state'] == 'missing'


def test_without_node_nothing_is_installed_and_pis_page_is_the_way_on(monkeypatch):
    monkeypatch.setattr(launch.shutil, 'which', lambda name: None)
    opened = []
    from overtime_roster.app import assistant_ctl
    monkeypatch.setattr(assistant_ctl.webbrowser, 'open', opened.append)
    ctl, api = app()
    api.assistant_open()
    jobwait.settle(ctl)                   # pi --version runs on a thread of its own
    assert shown(ctl)['pi'] == {'state': 'nonode', 'text': launch.MSG_NO_NODE, 'can': False}
    api.terminal_pi()
    assert shown(ctl)['state'] == 'bad' and shown(ctl)['text'] == launch.MSG_NO_NODE
    with pytest.raises(launch.TerminalError, match='Node.js'):
        launch.install_pi()
    api.terminal_pi_page()
    assert opened == ['https://pi.dev']


def test_opening_the_window_or_the_app_asks_nothing_of_the_internet(monkeypatch):
    def nothing(*_a, **_k):
        raise AssertionError('no request before a press')
    monkeypatch.setattr(fetch, 'read_zip', nothing)
    monkeypatch.setattr(launch, 'install_pi', nothing)
    ctl, api = app()
    api.assistant_open()
    api.terminal_pi_check()
    assert shown(ctl)['open']


# --- a run with the real extension, a made-up pi and a made-up service --------------------------------------------
class Service(http.server.BaseHTTPRequestHandler):
    """A made-up AI service in DeepSeek's shape: it takes GOOD_KEY and refuses any other key as DeepSeek does."""
    def do_POST(self):
        self.rfile.read(int(self.headers['content-length']))
        ok = self.headers.get('authorization') == f'Bearer {GOOD_KEY}'
        if ok and getattr(self.server, 'busy', 0):       # a passing fault: pi tries again by itself
            self.server.busy -= 1
            self.send_response(500)
            self.end_headers()
            return self.wfile.write(b'{"error": {"message": "server error"}}')
        body = {'choices': [{'message': {'content': 'I see the game.'}}]} if ok else \
            {'error': {'message': 'Authentication Fails, Your api key is invalid', 'type': 'authentication_error'}}
        self.send_response(200 if ok else 401)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *_a):
        pass


class Url(str):
    """The made-up service's address; .server lets a test make it fail once."""
    def __new__(cls, url, server):
        self = super().__new__(cls, url)
        self.server = server
        return self


@pytest.fixture
def service():
    server = http.server.HTTPServer(('127.0.0.1', 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Url(f'http://127.0.0.1:{server.server_port}', server)
    server.shutdown()


def closed_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return f'http://127.0.0.1:{port}'


@pytest.fixture
def terminal(monkeypatch):
    """Overtime with the real terminal files in a made-up pack, and pi = node fake_pi.mjs. Each start runs the real start.mjs."""
    files = {p.relative_to(SKILLS).as_posix(): p.read_bytes() for p in (SKILLS / 'terminal').rglob('*')
             if p.is_file() and '__pycache__' not in p.parts}
    files['skills/overtime-troubleshoot/SKILL.md'] = b'---\nname: overtime-troubleshoot\ndescription: x\n---\nx\n'
    monkeypatch.setattr(pack, 'FILES', {n: hashlib.sha256(b).hexdigest() for n, b in files.items() if n.startswith('terminal/')})
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as z:
        for n, b in files.items():
            z.writestr('TallCedar-Terminal-Skills-x/' + n, b)
    monkeypatch.setattr(fetch, 'read_zip', lambda progress=None: data.getvalue())
    monkeypatch.setattr(launch, 'find_pi', lambda app_dir=None: [NODE, str(FAKE_PI)])
    monkeypatch.setenv('FAKE_PI_VERSION', '1.12.0')

    def no_link(*_a, **_k):
        raise launch.TerminalError('no shortcut here')
    monkeypatch.setattr(launch, 'make_link', no_link)
    seen, real = [], subprocess.Popen

    def popen(argv, **kw):          # the terminal's console window, run here to its end; any other program as it is
        if not (len(argv) == 3 and argv[1].endswith('start.mjs')):
            return real(argv, **kw)
        p = real(argv, env=kw['env'], cwd=kw['cwd'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                 encoding='utf-8')
        stdout, stderr = p.communicate(timeout=120)
        seen.extend(json.loads(line.split('FAKEPI ', 1)[1]) for line in stdout.splitlines() if 'FAKEPI ' in line)   # after the window's size
        assert p.returncode == 0, stdout + stderr
    monkeypatch.setattr(launch.subprocess, 'Popen', popen)

    def play(api, ctl, script, url, press=None):
        seen.clear()
        monkeypatch.setenv('FAKE_PI_SCRIPT', json.dumps(script))
        monkeypatch.setenv('FAKE_PI_SERVICE', url)
        (press or api.terminal_start)()
        jobwait.settle(ctl, 120)
        if press is None:
            assert shown(ctl).get('state') == 'good', (shown(ctl), ctl.host.lines, ctl.status)
        return [s['notify'] for s in seen if 'notify' in s], seen[-1]
    return play


def every_file(root):
    return {p: p.read_bytes() for p in Path(root).rglob('*') if p.is_file()}


def everything_overtime_shows(ctl):
    """Every slice the page can get, the Details lines and the events sent to it."""
    out = []
    for name, snapshot in ctl.host.sources.items():
        try:
            out.append(json.dumps(snapshot(), default=str))
        except Exception as err:  # noqa: BLE001 (a slice that cannot be built here shows nothing)
            out.append(repr(err))
    return ''.join(out) + json.dumps(ctl.host.lines) + json.dumps(ctl.host._events, default=str)


@needs_all
def test_a_false_key_is_only_in_pis_own_key_file(terminal, service):
    root = Path(paths.home_path())
    OPENED.clear()
    WATCH.set()
    try:
        ctl, api = app(disk=True)            # disk: the Details lines go to logs/app.log too
        api.assistant_open()
        jobwait.settle(ctl)                   # pi --version runs on a thread of its own
        assert shown(ctl)['pi']['state'] == 'ok' and not shown(ctl)['terminal']
        api.terminal_get()
        jobwait.settle(ctl)
        said, end = terminal(api, ctl, [['login', 'deepseek', FALSE_KEY], ['command', 'test']], service)
        api.assistant_close()
        api.assistant_open()
        ctl.host.log('a line after the run')
        shows = everything_overtime_shows(ctl)
    finally:
        WATCH.clear()
    assert said[-1] == 'The key was not accepted by deepseek. Type /login and paste it again.'
    assert 'To start:' in end['header'], 'the first time says what to type'
    keys = root / 'terminal' / 'agent' / 'auth.json'
    holding = sorted(p.relative_to(root).as_posix() for p, b in every_file(root).items() if FALSE_KEY.encode() in b)
    assert holding == ['terminal/agent/auth.json']
    assert (root / 'logs' / 'app.log').is_file() and (root / 'terminal' / 'start.json').is_file()
    assert FALSE_KEY not in shows
    assert not any(os.path.basename(p) == 'auth.json' for p in OPENED), 'Overtime never opens pi\'s key file'
    assert not (root / 'terminal' / 'ready.json').exists() and shown(ctl)['ready'] is None

    # Sign out: asked first, then the key is gone from every file
    api.terminal_signout()
    assert keys.exists() and ctl.shell.asking['title'] == 'Sign out of the TallCedar terminal?'
    ctl.shell.answer(ctl.shell.asking['id'], 'out')
    assert not keys.exists()
    assert not [p for p, b in every_file(root).items() if FALSE_KEY.encode() in b]


@needs_all
def test_a_key_that_works_sets_it_up_and_account_remove_takes_only_that_key_out(terminal, service):
    root = Path(paths.home_path())
    ctl, api = app()
    api.assistant_open()
    api.terminal_get()
    jobwait.settle(ctl)
    said, _end = terminal(api, ctl, [['key', 'openai', OTHER_KEY], ['login', 'deepseek', GOOD_KEY], ['command', 'test'],
                                     ['command', 'account']], service)
    assert said[0] == 'It works: the AI answered and looked at Overtime. It cannot see pictures: use another one for photos (/model switches).'
    assert 'AI service: deepseek' in said[1] and 'This talk so far: $0.0012' in said[1] and '/account remove' in said[1]
    assert launch.ready() == {'service': 'deepseek', 'model': 'deepseek-v4-pro', 'images': False}
    assert GOOD_KEY not in (root / 'terminal' / 'ready.json').read_text()
    api.assistant_open()
    assert shown(ctl)['ready'] == {'service': 'deepseek', 'model': 'deepseek-v4-pro', 'images': False}

    said, end = terminal(api, ctl, [['login', 'deepseek', GOOD_KEY], ['model', 'deepseek-flash'], ['command', 'account', 'remove']], service)
    assert said == ['DeepSeek V4.1 Flash: It can see pictures.',
                    'The key of deepseek is removed from this terminal. Type /login to add one again.']
    kept = json.loads((root / 'terminal' / 'agent' / 'auth.json').read_text())
    assert kept == {'openai': {'type': 'api_key', 'key': OTHER_KEY}}
    assert not [p for p, b in every_file(root).items() if GOOD_KEY.encode() in b]
    assert launch.ready() is None


@needs_all
@pytest.mark.parametrize('script, url, says', [
    ([['login', 'deepseek', GOOD_KEY], ['command', 'test']], 'closed', 'There is no connection to deepseek. Check the internet, then try again.'),
    ([['model', 'deepseek'], ['command', 'test']], 'service', 'There is no key for deepseek yet. Type /login and paste your key.'),
    ([['command', 'test']], 'service', 'Sign in first: /login'),
])
def test_no_internet_and_no_key_are_one_sentence_each(terminal, service, script, url, says):
    ctl, api = app()
    api.assistant_open()
    api.terminal_get()
    jobwait.settle(ctl)
    said, _end = terminal(api, ctl, script, closed_port() if url == 'closed' else service)
    assert said[-1] == says
    assert launch.ready() is None


@needs_all
def test_a_fault_that_passes_on_pis_second_try_still_counts_as_working(terminal, service):
    ctl, api = app()
    api.assistant_open()
    api.terminal_get()
    jobwait.settle(ctl)
    service.server.busy = 1
    said, _end = terminal(api, ctl, [['login', 'deepseek', GOOD_KEY], ['command', 'test']], service)
    assert len(said) == 1 and said[0].startswith('It works:'), 'no warning about a try that pi repeated'
    assert launch.ready()['service'] == 'deepseek'


def test_the_empty_key_file_pi_writes_itself_is_not_a_key():
    keys = launch.folders()['agent'] / 'auth.json'
    keys.parent.mkdir(parents=True, exist_ok=True)
    keys.write_text('{}')
    assert launch.has_key() is False


def test_ready_needs_the_checked_pack_and_holds_no_more_than_three_facts(tmp_path, monkeypatch):
    root = launch.folders(str(tmp_path))['root']
    root.mkdir(parents=True)
    (root / 'ready.json').write_text(json.dumps({'service': 'deepseek', 'model': 'm', 'images': True, 'key': FALSE_KEY}))
    monkeypatch.setattr(fetch, 'installed', lambda app_dir=None: False)
    assert launch.ready(str(tmp_path)) is None
    monkeypatch.setattr(fetch, 'installed', lambda app_dir=None: True)
    assert launch.ready(str(tmp_path)) == {'service': 'deepseek', 'model': 'm', 'images': True}
    for bad in ('', '[]', '{"model": "m"}', '{"service": 5}', 'x' * 5000):
        (root / 'ready.json').write_text(bad)
        assert launch.ready(str(tmp_path)) is None


def test_sign_out_deletes_without_opening(tmp_path):
    f = launch.folders(str(tmp_path))
    f['agent'].mkdir(parents=True)
    (f['agent'] / 'auth.json').write_text(json.dumps({'deepseek': {'type': 'api_key', 'key': FALSE_KEY}}))
    (f['root'] / 'ready.json').write_text('{}')
    OPENED.clear()
    WATCH.set()
    try:
        launch.sign_out(str(tmp_path))
        launch.sign_out(str(tmp_path))          # twice: nothing left is no error
    finally:
        WATCH.clear()
    assert not (f['agent'] / 'auth.json').exists() and not (f['root'] / 'ready.json').exists()
    assert OPENED == []


def test_sign_out_is_offered_while_the_key_file_is_there_even_before_a_good_answer():
    keys = launch.folders()['agent'] / 'auth.json'
    keys.parent.mkdir(parents=True, exist_ok=True)
    keys.write_text(json.dumps({'deepseek': {'type': 'api_key', 'key': FALSE_KEY}}))     # a key that never gave a good answer
    OPENED.clear()
    WATCH.set()
    try:
        ctl, api = app()
        api.assistant_open()
    finally:
        WATCH.clear()
    assert shown(ctl)['ready'] is None and shown(ctl)['key'] is True
    assert not any(os.path.basename(p) == 'auth.json' for p in OPENED), 'only looked at, never opened'
    api.terminal_signout()
    ctl.shell.answer(ctl.shell.asking['id'], 'out')
    assert not keys.exists() and shown(ctl)['key'] is False


def test_the_words_say_what_happens(npm, monkeypatch):
    from overtime_roster.app import assistant_ctl
    assert '/login' in assistant_ctl.MSG_NOT_SET_UP and '/test' in assistant_ctl.MSG_NOT_SET_UP, 'set up means it answered well'
    ctl, api = app()
    api.assistant_open()
    jobwait.settle(ctl)
    assert 'Get pi downloads it from the internet' in shown(ctl)['pi']['text']

    def old(pi=None, run=None):
        raise launch.TerminalError(f'pi 1.10.4 is too old for the TallCedar terminal. It needs 1.11.0 or newer. Update it with: {launch.GET_PI}')
    monkeypatch.setattr(launch, 'check_pi', old)
    api.terminal_pi_check()
    jobwait.settle(ctl)
    assert shown(ctl)['pi']['text'].endswith('Update pi downloads a newer one from the internet.')

    keys = launch.folders()['agent'] / 'auth.json'
    keys.parent.mkdir(parents=True, exist_ok=True)
    keys.write_text('{}')
    api.terminal_signout()
    assert ctl.shell.asking['lines'][0].startswith('Every key typed in the terminal is removed from this PC.')
    ctl.shell.answer(ctl.shell.asking['id'], 'out')
    assert shown(ctl)['text'] == 'Signed out. Every key of the terminal is removed from this PC.'


@pytest.mark.skipif(not NODE or not (Path(os.environ.get('OT24_JSDOM', '')) / 'node_modules' / 'jsdom').is_dir(),
                    reason='node or jsdom is not here (set OT24_JSDOM)')
def test_the_assistant_window_shows_the_three_steps():
    web = Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js'
    out = subprocess.run([NODE, str(Path(__file__).with_name('terminal_pages_harness.mjs')), str(web), 'assistant'], capture_output=True,
                         text=True, timeout=180)
    assert out.returncode == 0 and 'OK assistant' in out.stdout, out.stdout + out.stderr
