"""The shell: the Help bar's status line, the app's flags, the Question dialog and the calls every tab shares (the tab
in view, a folder or file to open, the error log, a folder picker, the credits' links).

The status slice never takes the controller's lock: a job that holds it must not hold up the Help bar (window/host.py
sends status first). The Question has its own small lock for the same reason.
"""
import datetime
import os
import threading
import time
import webbrowser

from . import about, builds, launch, paths
from .registry import Part

TEAM_TABS = ('roster', 'lines', 'strategy')
TAB_LABELS = {'home': 'Home', 'setup': 'Settings', 'patch': 'Patch', 'roster': 'Roster', 'lines': 'Lines',
              'strategy': 'Strategy', 'mods': 'Mods', 'suite': 'Suite'}
OPEN_KINDS = ('.txt', '.log', '.csv', '.json', '.md')       # files open_path may open (never a program)
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def friendly_date(stamp, now=None):
    """'2026-10-20 21:14' (or a time.time()) in words: today at 21:14, yesterday at 21:14, 20 Oct at 21:14, 2 Oct 2025
    at 18:11 in another year. A date alone loses the 'at'. '' for nothing; a stamp it cannot read comes back as it is."""
    if stamp in (None, ''):
        return ''
    try:
        if isinstance(stamp, (int, float)):
            when, clock = datetime.datetime.fromtimestamp(stamp), True
        else:
            text = str(stamp).strip()
            when, clock = datetime.datetime.fromisoformat(text), len(text) > 10
    except (ValueError, OSError, OverflowError):
        return str(stamp)
    if when.tzinfo is not None:         # GitHub's dates are UTC
        when = when.astimezone().replace(tzinfo=None)
    now = now or datetime.datetime.now()
    at = f' at {when:%H:%M}' if clock else ''
    if when.date() == now.date():
        return f'today{at}'
    if when.date() == now.date() - datetime.timedelta(days=1):
        return f'yesterday{at}'
    day = f'{when.day} {MONTHS[when.month - 1]}' + (f' {when.year}' if when.year != now.year else '')
    return day + at


def age_days(stamp, now=None):
    """Whole days since a saved roster's file time; 0 for nothing or a time it cannot read."""
    if not stamp:
        return 0
    try:
        return max(0, int(((time.time() if now is None else now) - float(stamp)) // 86400))
    except (TypeError, ValueError, OverflowError):
        return 0


class Shell(Part):
    SLICES = {'status': 'status', 'app': 'app', 'question': 'question'}
    CALLS = {'tab': 'tab', 'answer': 'answer', 'open_error_log': 'open_error_log', 'open_path': 'open_path',
             'open_link': 'open_link', 'pick_folder': 'pick_folder'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self._lock = threading.Lock()
        self.asking = None      # the question shown: {id, title, lines, buttons, tone}
        self._answers = {}      # answer -> what it does
        self._asked = 0

    # --- the tab in view -------------------------------------------------------------------------------------------
    def tab(self, name):
        """The page shows another tab: the one it leaves hides, the one it shows hears of it and follows the rail."""
        c = self.ctl
        if name not in TAB_LABELS:
            return {'error': 'There is no such tab.'}
        old, c.tab_name = c.tab_name, name
        if c.prefs.get('tab_name') != name:
            c.remember(tab_name=name)
        if old != name and c.tab_parts.get(old):
            c.tab_parts[old].hide()
        if c.tab_parts.get(name):
            c.tab_parts[name].shown()
        c.rail.shown(name)
        return None

    # --- slices ------------------------------------------------------------------------------------------------------
    def status(self):
        c = self.ctl
        return dict(c.status, busy=bool(c.busy))   # no lock: c.status is replaced whole, never changed in place

    def app(self):
        c = self.ctl
        build = c.builds.current
        saved = c.prefs.get('tab_name')
        start = saved if saved in TAB_LABELS else 'home'
        return {'start': start, 'busy': bool(c.busy), 'play': launch.play_state(c),
                'build': build.as_dict() if build else None}

    def question(self):
        with self._lock:
            return dict(self.asking) if self.asking else None

    # --- the Question dialog -----------------------------------------------------------------------------------------
    def ask(self, title, lines, buttons, answers=None, tone=''):
        """Show a question. buttons: [(label, answer, style: 'primary' | 'danger' | 'plain')]; answers: {answer: what
        to do} (run outside every lock once the player answered; an answer without one only closes the dialog).
        Returns the question's id. A new question replaces one still shown."""
        with self._lock:
            self._asked += 1
            self.asking = {'id': self._asked, 'title': title, 'lines': list(lines), 'tone': tone,
                           'buttons': [{'label': label, 'answer': answer, 'style': style}
                                       for label, answer, style in buttons]}
            self._answers = dict(answers or {})
            ident = self._asked
        self.ctl.changed('question')
        return ident

    def answer(self, ident, answer):
        with self._lock:
            if self.asking is None or str(self.asking['id']) != str(ident):
                return None     # an old dialog's answer (a double click)
            todo = self._answers.get(answer)
            self.asking, self._answers = None, {}
        self.ctl.changed('question')
        return todo() if todo else None

    def ask_unsaved(self, what, go):
        """The one question before a step that loses unsaved edits (`what`: 'open the other roster', 'switch the
        build', ...): Save first (saves, then goes on), Lose them (goes on) or Cancel. Without edits it goes on at
        once and returns what go() returns; otherwise {'asked': id}."""
        c = self.ctl
        n = c.parts['save'].unsaved()
        typed = [text for text in (part.drafts() for part in c.parts.values()) if text]
        if not n and not typed:
            return go()
        if not n:
            return {'asked': self.ask('Your changes are not applied', [*typed, f'Go back to apply them, or {what} and lose them.'],
                                      [('Go back', 'cancel', 'primary'), ('Lose them', 'lose', 'danger')], {'lose': go},
                                      tone='caution')}
        name = c.session.name
        edits = f'{n} edits in {name} are' if n != 1 else f'1 edit in {name} is'
        ident = self.ask('Your edits are not saved', [f'{edits} not saved yet.', *typed, f'Save first, or {what} and lose them.'],
                         [('Save first', 'save', 'primary'), ('Lose them', 'lose', 'danger'), ('Cancel', 'cancel', 'plain')],
                         {'save': lambda: c.parts['save'].save(None, then=go), 'lose': go}, tone='caution')
        return {'asked': ident}

    # --- shared calls ------------------------------------------------------------------------------------------------
    def open_link(self, ident):
        """Open a credit's page in the browser (the About window; only the known ones)."""
        url = about.link(ident)
        if not url:
            return {'error': 'There is no such link.'}
        webbrowser.open(url)
        return {'ok': True}

    def open_error_log(self):
        path = os.path.join(paths.app_home(), paths.LOGS, 'error.log')
        if not os.path.isfile(path):
            self.ctl.say('No errors were written down.', 'good')
            return {'ok': True}
        self.ctl.host.open_path(path)
        return {'ok': True}

    def open_path(self, what):
        """Open a folder (or a text file) in Windows: 'saves', 'build', 'backups', 'home', or a path the page was
        given. Programs are never opened."""
        c = self.ctl
        build = c.builds.current
        named = {'app': builds.app_folder(), 'home': paths.app_home(), 'backups': paths.app_dir(paths.BACKUPS),
                 'saves': build.save_dir if build else '', 'build': build.root if build else ''}
        path = named.get(what)
        if path is None:
            path = os.path.normpath(str(what or '').strip().strip('"')) if what else ''
        if not path or not (os.path.isdir(path) or (os.path.isfile(path)
                                                    and os.path.splitext(path)[1].lower() in OPEN_KINDS)):
            c.say('That folder is not there.', 'bad')
            return {'error': 'That folder is not there.'}
        c.host.open_path(path)
        return None

    def pick_folder(self, start=''):
        """Windows' folder picker: {path}, {cancelled}, or {type: true} in browser mode (no window to show it in:
        the page asks for the path instead)."""
        path = self.ctl.host.pick(True, start or '')
        if path is None:
            return {'type': True}
        return {'path': path} if path else {'cancelled': True}
