"""The Assistant window: how a player's own AI helper is connected to Overtime (docs/BRIDGE.md). It shows the line to copy,
says whether the program is on this PC, and tries the bridge. Overtime writes nothing into another program's settings and
sends nothing anywhere: what the helper looks up goes to whoever made that helper.
The TallCedar terminal (ai/terminal) is downloaded from here, after a press, and opened. The page shows three steps: pi, the terminal's
files, and the AI the player signed in with inside the terminal. The key is typed there, in pi's own /login: it never comes here."""
import json
import os
import shutil
import subprocess
import sys
import webbrowser

from . import ghrelease, jobs, paths, procs
from .controller import Busy
from .registry import Part

SKILLS_URL = 'https://github.com/tallcedar-iptv/TallCedar-Terminal-Skills'     # '' hides it on the page
SECONDS = 60
TOOLS = (('claude', 'Claude Code', 'mcp add -s user'), ('pi', 'pi', 'mcp add'))
MSG_SILENT = "Overtime's connection did not answer. The Logs may say why."     # Test asks the bridge, not the helper
MSG_NOT_SET_UP = ('The TallCedar terminal is not set up yet. Open it from Tools, Assistant, type /login, then /test: '
                  'once it answers well, it is set up.')
LOG_LINES = 25          # the end of the game's log in "Ask why"
MOST_SETTINGS = 12      # changed settings named in "Help me tune"


def _tail(path, n=LOG_LINES):
    """The last `n` lines of a log, cut to 200 characters each, without names, e-mails, tokens or the folders of paths."""
    from ..ai import redact
    try:
        with open(path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - (64 << 10)))
            text = f.read().decode('utf-8', 'replace')
    except OSError:
        return []
    lines = [line.strip() for line in text.splitlines() if line.strip()][-n:]
    return [redact.scrub_paths(line)[:200] for line in lines]


def tune_text(ctl):
    """What the Tuner page holds, as the start of a question to the terminal."""
    build = ctl.builds.current
    out = ['Help me tune how NHL 24 plays, with the Tuner.']
    if build:
        out.append(f'Game: {build.name}.')
    tuner = ctl.parts['tuner'].tuner
    v = tuner.view() if tuner else {}
    if v.get('state') == 'ready':
        rows = (tuner.rows({'changed': True}).get('rows') or [])[:MOST_SETTINGS]
        if rows:
            named = '; '.join(f"{r['words']}: {r['value']} (game {r['game']})" for r in rows)
            more = f' and {v["changed"] - len(rows)} more' if v['changed'] > len(rows) else ''
            out.append(f'Settings I changed: {named}{more}.')
        else:
            out.append("Every setting is the game's own.")
        on = [p['name'] for p in v.get('presets') or [] if p.get('on')]
        if on:
            out.append('Presets on: ' + ', '.join(on) + '.')
    out.append('What I want: ')
    return '\n'.join(out)


def team_text(ctl, picture=''):
    """The team the Teams page shows, its colours and the picture picked there, as the start of a question to the terminal."""
    v = ctl.parts['teams'].view()
    team = next((t for t in v.get('teams') or [] if t['id'] == v.get('team')), None)
    out = [f'Help me design a new look for {team["name"]} in NHL 24.' if team else 'Help me design a new look for a team in NHL 24.']
    for g in v.get('colours') or []:
        out.append(f'{g["label"]} colours now: ' + ', '.join(f'{c["label"]} #{c["value"]}' for c in g['colours']) + '.')
    pic = next((p for g in v.get('groups') or [] for p in g['pictures'] if p['key'] == picture), None) if picture else None
    if pic:
        out.append(f'The picture I picked: {pic["title"]}' + (f', {pic["w"]} x {pic["h"]} pixels' if pic.get('w') else '') + '.')
    out.append('What I want: ')
    return '\n'.join(out)


def crash_text(build, said, log=''):
    """NHL 24 closed by itself: what happened and the end of its log, without names and paths."""
    from ..ai import redact
    out = [redact.scrub_paths(said)]
    if build:
        out.append(f'Game: {redact.scrub_paths(build.name)}.')
    lines = _tail(log) if log else []
    if lines:
        out += ["The last lines of the game's log (names and paths taken out):", *lines]
    else:
        out.append('The game wrote no log this time.')
    out.append('Why did it close, and what can I try?')
    return '\n'.join(out)


def command():
    """[program, arguments...] that starts the bridge of this very Overtime."""
    if getattr(sys, 'frozen', False):
        return [os.path.abspath(sys.executable), '--bridge']
    source = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return [os.path.abspath(sys.executable), os.path.join(source, 'bridge.py')]


def quoted(text):
    """One argument as PowerShell and the old command prompt both read it. A $ or ` in a folder's name needs PowerShell."""
    if text.startswith('--') and text != '--':
        return text
    return "'" + text.replace("'", "''") + "'" if any(c in text for c in '$`') else f'"{text}"'


def line(tool, words):
    """What the player copies. The -- is in quotes: PowerShell takes a bare one away before the program sees it."""
    return ' '.join([tool, words, 'overtime', quoted('--'), *map(quoted, command())])


def there(tool):
    if shutil.which(tool):
        return True
    return tool == 'pi' and any(os.path.isfile(os.path.join(os.path.expanduser('~'), '.pi', 'agent', 'bin', n))
                                for n in ('pi.cmd', 'pi.ps1', 'pi.exe'))


def ask_bridge():
    """Start the bridge as an agent would and ask for its status. Returns how many actions it offers. OSError or ValueError."""
    def message(i, method, **params):
        return json.dumps({'jsonrpc': '2.0', 'id': i, 'method': method, 'params': params})
    text = '\n'.join((message(1, 'initialize', clientInfo={'name': 'Overtime'}), message(2, 'tools/list'),
                      message(3, 'tools/call', name='app_status', arguments={}))) + '\n'
    env = {**procs.clean_environment(), 'OT24_APP_DIR': paths.home_path()}
    try:
        done = subprocess.run(command(), input=text.encode(), capture_output=True, env=env, timeout=SECONDS,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        raise ValueError(MSG_SILENT) from None
    got = {}
    for one in done.stdout.decode('utf-8', 'replace').splitlines():
        try:
            reply = json.loads(one)
            got[reply['id']] = reply['result']
        except (ValueError, KeyError, TypeError):
            continue
    if not {1, 2, 3} <= set(got) or got[3].get('isError'):
        raise ValueError(MSG_SILENT)
    return len(got[2]['tools'])


class AssistantCtl(Part):
    SLICES = {'assistant': 'view', 'helper': 'helper'}
    CALLS = {'assistant_open': 'open', 'assistant_close': 'close', 'assistant_test': 'test', 'assistant_skills': 'skills',
             'terminal_get': 'get_terminal', 'terminal_start': 'start_terminal', 'terminal_pi': 'get_pi',
             'terminal_pi_check': 'check_pi', 'terminal_pi_page': 'pi_page', 'terminal_signout': 'sign_out',
             'painter_save': 'save_painter', 'painter_forget': 'forget_painter',
             'helper_look': 'look', 'helper_ask': 'ask'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.shown, self.state, self.text, self.tools, self.terminal = False, '', '', [], False
        self.painter = None
        self.pi, self.set_up, self.key = {'state': '', 'text': ''}, None, False
        self._pi_turn = 0       # the newest look at pi; an older one that ends later is dropped
        self._helper = None     # True once the terminal was set up (launch.ready); None: not looked at yet
        self._got = False       # the terminal's files are downloaded: Tools and the pages open it, else offer to get it

    def view(self):
        if not self.shown:
            return {'open': False}
        return {'open': True, 'tools': self.tools, 'state': self.state, 'text': self.text, 'skills': SKILLS_URL,
                'terminal': self.terminal, 'painter': self.painter, 'pi': self.pi, 'ready': self.set_up, 'key': self.key}

    def _set(self, state, text=''):
        self.state, self.text = state, text
        self.ctl.changed('assistant')

    # --- the three buttons of 02_context-buttons: only once the terminal was set up -----------------------------------
    def helper(self):
        """What the pages get about the terminal. ready: it answered once, so the page buttons show. downloaded: its files
        are here, so "TallCedar Terminal" opens it (else it reads "Get TallCedar Terminal")."""
        if self._helper is None:
            self._helper, self._got = self.helper_ready(), self.downloaded()
        return {'ready': self._helper, 'downloaded': self._got}

    def downloaded(self):
        try:
            return bool(self._terminal()[0].installed())
        except OSError:
            return False

    def helper_ready(self):
        try:
            return self._terminal()[1].ready() is not None
        except OSError:
            return False

    def look(self):
        """Looks again (local files only), when a page with a button is shown: the terminal may have been set up meanwhile."""
        now, got = self.helper_ready(), self.downloaded()
        if (now, got) != (self._helper, self._got):
            self._helper, self._got = now, got
            self.ctl.changed('helper')
        return {'ready': now, 'downloaded': got}

    def ask(self, kind, picture=''):
        """Help me tune (kind 'tune') or Design with AI ('team'): opens the terminal with the facts in its input line, not sent."""
        if not self.look()['ready']:
            return self.ctl.say(MSG_NOT_SET_UP, 'bad')
        if kind == 'tune':
            text = tune_text(self.ctl)
        elif kind == 'team':
            text = team_text(self.ctl, str(picture or '')[:200])
        else:
            return None
        self.open_with(text)

    def ask_crash(self, build, said, log=''):
        """Ask why, in the question shown when NHL 24 closed by itself."""
        self.open_with(crash_text(build, said, log))

    def open_with(self, text):
        _fetch, launch = self._terminal()
        build, session = self.ctl.builds.current, self.ctl.session
        try:
            self.ctl.job('Opening the TallCedar terminal...',
                         lambda: launch.start(game=build.name if build else '', roster=session.name if session else '', ask=text),
                         lambda _r: self.ctl.say('The terminal is opening with your question in its line. Read it, then press Enter.', 'good'),
                         lambda why: self.ctl.say(why, 'bad'), expected=(ValueError, OSError))
        except Busy:
            self.ctl.say('Another step is still running. Try again when it is done.', 'bad')

    def open(self):
        self.tools = [{'id': i, 'name': name, 'there': there(i), 'line': line(i, words)} for i, name, words in TOOLS]
        self.terminal = self._terminal()[0].installed()
        self.painter = self._painter()
        self._look_pi_later()
        self.set_up = self._terminal()[1].ready()
        self.key = self._terminal()[1].has_key()
        self.shown = True
        self._set('')
        self.look()

    def _look_pi(self):
        self._pi_turn += 1
        self.pi = self._pi_state()

    def _look_pi_later(self):
        """_look_pi on a thread of its own, for a press: `pi --version` can take a while and the window must not wait for it."""
        if self.pi.get('state') in ('', None):
            self.pi = {'state': 'looking', 'text': 'Looking for pi on this PC...', 'can': False}
        self._pi_turn += 1
        turn = self._pi_turn

        def done(pi):
            if turn == self._pi_turn:
                self.pi = pi
                self.ctl.changed('assistant')
        jobs.run(self._pi_state, done, lambda why: done({'state': 'broken', 'text': why, 'can': False}))

    def _pi_state(self):
        """pi's step on the page: {state: ok | missing | nonode | old | broken, text}. Runs `pi --version` on this PC; no network."""
        launch = self._terminal()[1]
        try:
            _pi, v = launch.check_pi()
        except launch.TerminalError as err:
            text = str(err)
            state = 'old' if 'too old' in text else 'missing' if 'needs pi' in text else 'broken'
            if state == 'missing' and not launch.can_install():
                state, text = 'nonode', launch.MSG_NO_NODE
            elif state == 'missing':
                text = 'pi, a free program, is not on this PC yet. Get pi downloads it from the internet into Overtime\'s own folder.'
            elif launch.can_install():                       # the button below does what the command line would
                text = text.split(' Update it with:')[0] + {'old': ' Update pi downloads a newer one from the internet.',
                                                            'broken': ' Get pi downloads it from the internet.'}.get(state, '')
            return {'state': state, 'text': text, 'can': launch.can_install()}
        return {'state': 'ok', 'text': f'pi {".".join(map(str, v))} is on this PC.', 'note': launch.tried(v), 'can': launch.can_install()}

    def check_pi(self):
        self._look_pi_later()
        self._set('')

    def get_pi(self):
        """Install pi from npm into Overtime's folder: only ever after this press."""
        launch = self._terminal()[1]
        if not launch.can_install():
            self._look_pi()
            return self._set('bad', launch.MSG_NO_NODE)

        def done(_at):
            self._look_pi()
            self._set('good' if self.pi['state'] == 'ok' else 'bad', 'pi is ready.' if self.pi['state'] == 'ok' else self.pi['text'])
        self._job('Getting pi...', launch.install_pi, done)

    def pi_page(self):
        webbrowser.open(self._terminal()[1].PI_PAGE)

    def sign_out(self):
        """Asks first: every key typed in the terminal (pi's whole key file of it) is deleted from this PC."""
        launch = self._terminal()[1]

        def out():
            try:
                launch.sign_out()
            except OSError:
                return self._set('bad', 'The keys could not be removed. Close the terminal, then try again.')
            self.set_up, self.key = launch.ready(), launch.has_key()
            self._set('good', 'Signed out. Every key of the terminal is removed from this PC.')
            self.look()
        self.ctl.shell.ask('Sign out of the TallCedar terminal?', [
            'Every key typed in the terminal is removed from this PC. Close the terminal first.'],
            [('Sign out', 'out', 'danger'), ('Cancel', 'cancel', 'plain')], {'out': out}, tone='caution')

    def close(self):
        self.shown = False
        self._set('')
        self.look()

    def test(self):
        try:
            self.ctl.job("Testing Overtime's connection...", ask_bridge, lambda n: self._set('good', f'It answers, with {n} actions.'),
                         lambda text: self._set('bad', text), expected=(ValueError, OSError))
        except Busy:
            return self._set('bad', 'Another step is still running. Try again when it is done.')
        self._set('busy')

    @staticmethod
    def _terminal():
        from ..ai.terminal import fetch, launch         # late: launch.py uses command() above
        return fetch, launch

    def _job(self, text, work, done):
        try:
            self.ctl.job(text, work, done, lambda why: self._set('bad', why), expected=(ValueError, OSError, ghrelease.ReleaseError))
        except Busy:
            return self._set('bad', 'Another step is still running. Try again when it is done.')
        self._set('busy')

    def get_terminal(self):
        """Download the TallCedar terminal: only ever after this press."""
        fetch, _launch = self._terminal()

        def done(_path):
            self.terminal = True
            self._set('good', 'The terminal is ready. Press Open.')
            self.look()
        self._job('Downloading the TallCedar terminal...', fetch.install, done)

    def start_terminal(self):
        _fetch, launch = self._terminal()
        build, session = self.ctl.builds.current, self.ctl.session
        work = lambda: launch.start(game=build.name if build else '', roster=session.name if session else '')
        said = 'The terminal is opening in its own window.'
        if self.shown:
            return self._job('Opening the TallCedar terminal...', work, lambda _r: self._set('good', said))

        def failed(why):            # pressed in Tools or on a page: the window opens to say why and to fix it
            self.open()
            self._set('bad', why)
        try:
            self.ctl.job('Opening the TallCedar terminal...', work, lambda _r: self.ctl.say(said, 'good'), failed,
                         expected=(ValueError, OSError))
        except Busy:
            self.ctl.say('Another step is still running. Try again when it is done.', 'bad')

    @staticmethod
    def _painter():
        """The picture service that is set, without its key: that never goes to a page."""
        from ..ai import painter, secret
        c = painter.painter()
        return {'url': c['url'], 'model': c['model']} if c and secret.load() else None

    def save_painter(self, url, model, key=''):
        from ..ai import painter
        try:
            painter.set_painter(str(url).strip(), str(model).strip(), str(key).strip())
        except ValueError as err:
            return self._set('bad', str(err))
        except OSError:
            return self._set('bad', 'Windows did not keep the key. Nothing was saved.')
        self.painter = self._painter()
        self._set('good', 'Saved. A helper can use it from now on.')

    def forget_painter(self):
        from ..ai import painter
        try:
            painter.forget_painter()
        except OSError:
            return self._set('bad', 'It could not be removed. Try again.')
        self.painter = self._painter()
        self._set('good', 'Removed, with its key.')

    def skills(self):
        if SKILLS_URL:
            webbrowser.open(SKILLS_URL)
