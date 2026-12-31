"""The app's shared state: the lock, the builds, the open roster, the busy flag, the status line, the settings. What each
tab does is in its own part (registry.py); window/api.py dispatches the page's calls to `calls`.

Python pushes a slice again whenever a part says it changed (ctl.changed); window/host.py sends it. docs/CONTRACT.md.
"""
import contextlib
import threading

import nhl24_core as core

from . import builds, jobs, paths, registry, settings
from .shell import TEAM_TABS


class Busy(RuntimeError):
    """Another job runs (the message names it)."""


class Controller:
    def __init__(self, host, reopen=True):
        self.host = host
        self.lock = threading.RLock()
        self.prefs = settings.load()
        self._prefs_n = 0           # the number of the newest snapshot of prefs (under self.lock)
        self._prefs_done = 0        # the number of the newest snapshot on disk (under self._prefs_write)
        self._prefs_write = threading.Lock()
        core.use_cache_dir(paths.app_dir(paths.CACHE))
        self.builds = builds.Builds(self)
        self.session = None         # the open roster (session.RosterSession), or None
        self.busy = None            # what the running job does, in words
        self.reading = threading.Lock()         # held by a thread that reads game files beside the jobs; job() waits for it
        self.status = {'text': '', 'tone': 'info', 'progress': None}
        self.tab_name = 'home'
        self.league = None          # the rail's league and team (rail.py sets them)
        self.team = None
        self.player = None          # the player picked on the Roster tab (roster_ctl.py sets it)
        self.parts = {}
        self.close_app = None       # set by the window/browser runner: closes the app without asking (app update)
        self.hide_app = lambda: None    # set by the window runner: hides Overtime while the game runs (no-op without a window)
        self.show_app = lambda: None    # set by the window runner: brings it back (no-op without a window)
        self.windowed = False       # True only while the window runner has a pywebview window
        self.calls = registry.attach(self)
        self.tab_parts = registry.tab_parts(self)
        self.shell, self.rail = self.parts['shell'], self.parts['rail']
        jobs.set_context(self.error_context)
        for part in self.parts.values():
            part.started()
        if reopen:
            try:
                self.parts['save'].reopen()
            except Busy as err:         # the app must start all the same; the roster can be opened by hand
                self.host.log(f'The last roster was not opened. {err}')
        for part in self.parts.values():
            part.ready()

    # --- the page ----------------------------------------------------------------------------------------------------
    def changed(self, *names):
        """Push these slices again. A name no part registers is ignored."""
        self.host.changed(*names)

    def changed_all(self):
        self.host.changed(*registry.slices())

    def say(self, text, tone='info', progress=None, amount=None):
        """The Help bar's line. tone: info | good | caution | bad; progress 0..1 (< 0: running, no end known); amount:
        a short count beside the % ("312 of 640 MB")."""
        status = {'text': text, 'tone': tone, 'progress': progress}
        if amount:
            status['amount'] = amount
        self.status = status
        self.changed('status')

    def toast(self, text, tone='info'):
        """A short note over the page that goes away by itself. tone as in say."""
        self.host.send('toast', {'text': text, 'tone': tone})

    def goto(self, tab):
        """Show another tab."""
        self.host.send('goto', tab)

    # --- work --------------------------------------------------------------------------------------------------------
    @contextlib.contextmanager
    def working(self, text):
        """Hold the busy flag around work in this thread. Busy when another job holds it."""
        self._claim(text)
        try:
            yield
        finally:
            self._release()
            self._notify_idle()

    def job(self, text, work, done=None, failed=None, expected=(), progress=-1):
        """work() in a background thread with the busy flag held and `text` on the Help bar. Then done(result), or
        failed(message); without `failed` the message goes to the Help bar in red. `expected`: exception types whose
        text is already plain words (anything else is written to error.log first). Returns the thread; raises Busy
        when another job runs. `progress`: where the bar starts, for a job that goes on where another stopped."""
        self._claim(text)
        self.say(text, 'info', progress)

        def clear_leftover():
            # The job said nothing final: its start line or its last progress line ("Decoding texture...") must not stay.
            status = self.status
            if status['text'] == text or status.get('progress') is not None:
                self.say('')

        def go():
            with self.reading:              # such a thread looks at `busy` once it has the lock, so none starts after this
                pass
            return work()

        def good(result):
            self._release()
            clear_leftover()
            if done:
                done(result)
            self._notify_idle()

        def bad(message):
            self._release()
            clear_leftover()
            (failed or (lambda m: self.say(m, 'bad')))(message)
            self._notify_idle()
        try:
            return jobs.run(go, good, bad, expected)
        except BaseException:
            self._release()
            raise

    def _claim(self, text):
        with self.lock:
            if self.busy:
                raise Busy(f'Wait for this to finish first: {self.busy}')
            self.busy = text
        self._busy_changed()

    def _release(self):
        with self.lock:
            self.busy = None
        self._busy_changed()

    def _busy_changed(self):
        self.changed('status', 'app', 'save', 'rosters', 'rosterupdate', 'ages', 'suite_jersey_match', 'prospectupdate', 'putback',
                     'suite_mods', 'suite_team', 'franchise', 'studio',
                     *(p.TAB for p in self.parts.values() if p.TAB))

    def _notify_idle(self):
        """No job runs now: parts that waited to start one (FranchiseCtl) may go on."""
        if self.busy:
            return
        for part in list(self.parts.values()):
            fn = getattr(part, 'idle', None)
            if fn:
                try:
                    fn()
                except Exception as err:  # noqa: BLE001 (the job is done; a part's idle must not take the app down)
                    self.host.log(f'After the job: {err}')

    # --- the settings ------------------------------------------------------------------------------------------------
    def remember(self, **kv):
        """Keep these settings (settings.json). Keys in use: docs/CONTRACT.md "Settings"."""
        with self.lock:
            self.prefs.update(kv)
            self._prefs_n += 1
            n, text = self._prefs_n, settings.dumps(self.prefs)
        self._write_prefs(n, text)

    def remember_update(self, key, merge):
        """Keep prefs[key] = merge(its current value) (settings.json). The merge runs under ctl.lock, so a change made
        in another thread meanwhile is never replaced by an older copy. Returns the new value."""
        with self.lock:
            value = merge(self.prefs.get(key))
            self.prefs[key] = value
            self._prefs_n += 1
            n, text = self._prefs_n, settings.dumps(self.prefs)
        self._write_prefs(n, text)
        return value

    def touch_prefs(self):
        """ctl.prefs was changed in memory by a part that writes later (delayed): the next flush_prefs writes it.
        Call it under ctl.lock, together with the change."""
        with self.lock:
            self._prefs_n += 1

    def _write_prefs(self, n, text):
        """The disk write, outside ctl.lock. An older snapshot never replaces a newer one."""
        with self._prefs_write:
            if n <= self._prefs_done:
                return
            ok = settings.save_text(text)
            if ok:
                self._prefs_done = n
        if not ok:
            self.host.log('Settings could not be saved: settings.json cannot be written.')

    def flush_prefs(self):
        """Make sure the newest settings are on disk (writes are synchronous, so this only waits for a write in
        another thread; for tests that restart the controller)."""
        with self.lock:
            n, text = self._prefs_n, settings.dumps(self.prefs)
        self._write_prefs(n, text)

    def shutdown(self):
        """The app is closing (any way out, also before os._exit): every part writes what it still holds, then the
        settings. Safe to call more than once."""
        for part in list(self.parts.values()):
            fn = getattr(part, 'shutdown', None)
            if fn:
                try:
                    fn()
                except Exception:  # noqa: BLE001 (closing must go on)
                    pass
        self.flush_prefs()

    # --- the builds and the open roster --------------------------------------------------------------------------------
    def pick_build(self, ident):
        """Make another build the current one. Its saves are its own, so the open roster closes: unsaved edits are
        asked about first."""
        if self.busy:
            raise Busy(f'Wait for this to finish first: {self.busy}')
        now = self.builds.current
        if now is not None and now.id == ident:
            return None

        def go():
            with self.lock:
                self.builds.pick(ident)
                self.parts['save'].close()
            self.builds_changed()
            self.parts['save'].reopen()
        return self.shell.ask_unsaved('switch the build', go=go)

    def edit(self, work, team=None, tab=None, slices=(), in_job=False):
        """How every tab changes the open roster: work(roster) calls one of nhl24_core's editing methods and returns its
        Edit (docs/CORE24.md), one step for Undo. `team`: the team number it belongs to (My edits, the rail's dot); None:
        no one team. Says the Edit's message, logs its changes and pushes what shows the roster, and `slices`. Refused
        while a job runs, unless it is that job's own (in_job). Returns the Edit, or {'error': text} with nothing
        changed."""
        try:
            with self.lock:
                if self.session is None:
                    raise core.EditError('Pick a roster in Settings first.')
                if self.busy and not in_job:
                    raise core.EditError(f'Wait for this to finish first: {self.busy}')
                made = self.session.edit(work, tab or self.tab_name, team)
        except core.CoreError as err:
            self.say(str(err), 'bad')
            return {'error': str(err)}
        if made['changed']:
            self.host.log(made['message'], *(f'  {line}' for line in made['changes']))
            self.edited(*slices)
        self.say(made['message'], 'good' if made['changed'] else 'info')
        return made

    def edited(self, *slices):
        """The open roster is another one than before (an edit, Undo, Save): push what shows it."""
        with self.lock:
            self.rail.edited()
        self.changed('save', 'rail', 'ages', 'suite_jersey_match', 'prospectupdate', *TEAM_TABS, *slices)

    def builds_changed(self):
        """A build was picked, found, moved or updated: every part hears of it."""
        with self.lock:
            for part in self.parts.values():
                part.build_changed()
        self.changed_all()

    def open_changed(self):
        """Another roster is open (or none): the rail starts over and every part drops what it kept."""
        with self.lock:
            self.player = None
            for part in self.parts.values():
                part.roster_changed()
        self.changed_all()

    def error_context(self):
        """What every error-log block says about the app (read without the lock: the failing job may hold it)."""
        s, b = self.session, self.builds.current
        return [('Job', self.busy or '-', False), ('Roster', s.slot if s else '(none open)', False),
                ('Tab', self.tab_name, False), ('Build', b.name if b else '(none found)', False),
                ('Folder', b.root if b else '', True), ('Saves', b.save_dir if b else '', True),
                ('App data', paths.app_home(), True)]
