"""The notice after an install or a Revert on the Mods tab that took Overtime's own edits off: what came off, and one button
that makes them again on the new files (suite_keep.py). It stays until the player answers it, also over a restart, and
belongs to one game folder. Nothing goes back by itself. docs/CONTRACT.md "Mods".
"""
import threading

from . import mods_engine, suite_engine, suite_keep
from .registry import Part
from .suite_common import Cancelled, SuiteError

MSG_NONE = 'There is nothing to put back for this game folder.'
MSG_TICK = 'Tick what you want back first.'
WHY_TEAMS = 'The installed package brings its own team colours, so these stay off while it is in.'


class PutBackCtl(Part):
    SLICES = {'putback': 'view'}
    CALLS = {'putback_apply': 'apply', 'putback_drop': 'drop', 'putback_cancel': 'cancel'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self._stop = threading.Event()
        self._taking = False                    # a take-off runs: its list is not settled yet
        self._running = False
        self._why = {}                          # item key -> why the last try did not work

    def _root(self):
        return getattr(self.ctl.parts.get('mods'), '_current_root', '') or ''

    def build_changed(self):
        self._why = {}
        self.ctl.changed('putback')

    # --- the Mods tab tells what it takes off ---------------------------------------------------------------------------
    def before(self, root, entries):
        """In the Mods job, before `entries` come off: keep what is needed to make them again. Never stops the job."""
        self._taking = True
        try:
            suite = self.ctl.parts['suite']
            suite._stop.clear()                 # a Suite job cancelled earlier must not stop the look at the files

            def index():
                suite._ensure_oodle_job()
                return suite._index_for_job(root)
            data = suite_keep.load_notice(root)
            suite_keep.save_notice(root, data['items'], suite_keep.read_items(root, entries, index))
        except Exception as err:  # noqa: BLE001
            self.ctl.host.log(f'What came off could not be remembered: {type(err).__name__}: {err}')

    def after(self, root):
        """The edits are off, or the job stopped on the way."""
        self._taking, self._why = False, {}
        try:
            suite_keep.settle_notice(root)
        except (SuiteError, OSError, KeyError, TypeError, ValueError) as err:
            self.ctl.host.log(f'What came off could not be remembered: {err}')
        self.ctl.changed('putback')

    # --- the notice -----------------------------------------------------------------------------------------------------
    def _items(self, root):
        """The items to show: not the ones the player has already done again."""
        if not root:
            return []
        items = suite_keep.load_notice(root)['items'] if self._taking else suite_keep.settle_notice(root)
        now = suite_keep.live(root)['entries'] if items else []
        out = []
        for item in items:
            if suite_keep.replaced_since(item, now):
                continue
            if item['key'] == suite_keep.UTAH and mods_engine.sets_teams(root):
                item = {**item, 'cannot': WHY_TEAMS}
            out.append(item)
        return out

    def view(self):
        root = self._root()
        try:
            items = self._items(root)
        except (OSError, KeyError, TypeError, ValueError, SuiteError):
            items = []
        state = (getattr(self.ctl.parts.get('mods'), 'state', None) or {}).get('status')
        return {'items': [{'id': i['key'], 'label': i['label'], 'cannot': i['cannot'], 'problem': self._why.get(i['key'], '')}
                          for i in items],
                'package': state == 'installed', 'busy': bool(self.ctl.busy), 'running': self._running}

    def drop(self):
        """The player wants none of them back."""
        if self.ctl.busy:
            return self._refuse(f'Wait for this to finish first: {self.ctl.busy}')
        root = self._root()
        if root:
            suite_keep.save_notice(root, [])
            suite_keep.tidy()
        self._why = {}
        self.ctl.changed('putback')
        return None

    def cancel(self):
        self._stop.set()
        if self._running:
            self.ctl.parts['suite']._stop.set()     # its index build looks at this one
        return None

    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        return {'error': why}

    # --- putting them back ----------------------------------------------------------------------------------------------
    def apply(self, keys):
        """Makes the ticked edits again, oldest first, each as its own Suite write with its own Undo."""
        c, root = self.ctl, self._root()
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        items = self._items(root)
        if not items:
            return self._refuse(MSG_NONE)
        wanted = [i for i in items if i['key'] in set(keys or ()) and not i['cannot']]
        if not wanted:
            return self._refuse(MSG_TICK)
        suite = c.parts['suite']
        self._stop.clear()
        suite._stop.clear()

        def one(n, item):
            self._make_again(root, item, n, len(wanted))

        def work():
            problem = suite_engine.game_problem(root, build_roots=[b.root for b in c.builds.all()])
            if problem:
                raise SuiteError(problem, 'process')
            suite._ensure_oodle_job()
            done, failed, stopped = [], {}, ''
            for n, item in enumerate(sorted(wanted, key=lambda i: i['when'])):
                if self._stop.is_set():
                    stopped = 'Cancelled.'
                    break
                try:
                    one(n, item)
                except Cancelled:
                    stopped = 'Cancelled.'
                    break
                except SuiteError as err:
                    if getattr(err, 'code', '') == 'process':
                        stopped = str(err)
                        break
                    failed[item['key']] = str(err)
                    c.host.log(f"Not put back: {item['label']}: {err}")
                    continue
                done.append(item)
                c.host.log(f"Put back: {item['label']}")
                suite_keep.save_notice(root, [i for i in suite_keep.load_notice(root)['items'] if i['key'] != item['key']])
            if not stopped:                     # answered: what was left unticked stays off, what failed stays named
                suite_keep.save_notice(root, [i for i in suite_keep.load_notice(root)['items'] if i['key'] in failed])
                suite_keep.tidy()
            return done, failed, stopped

        def end():
            self._running = False
            suite._refresh_after_write()
            c.changed('putback', 'mods', 'setup', 'suite', 'suite_mods', 'suite_centerice', 'suite_scorebug', 'suite_textures')

        def finished(result):
            done, failed, stopped = result
            self._why = failed
            for item in done:
                if item['key'] == 'scorebug':
                    self._tell_scorebug(suite, item['recipe'])
            end()
            names = ', '.join(i['label'] for i in done)
            text = ' '.join(filter(None, (
                stopped, f'Put back: {names}.' if done else 'Nothing was put back.',
                f"{len(failed)} could not be put back; the reason is on the Mods tab." if failed else '',
                'Undo is on Suite, Mods & restore.' if done and not failed and not stopped else '')))
            c.say(text, 'caution' if failed or stopped else 'good')

        def broke(message):
            end()
            c.say(message, 'bad')
        self._running = True
        try:
            c.job('Putting your edits back...', work, finished, broke, expected=(SuiteError,))
        except BaseException:
            self._running = False
            raise
        c.changed('putback')
        return None

    def _make_again(self, root, item, n, count):
        """Makes one edit of the notice again, in the running job."""
        c = self.ctl
        suite, setup = c.parts['suite'], c.parts['setup']

        def progress(text, done=None, total=None):
            share = done / total if done is not None and total else 0
            c.say(f"Putting back: {item['label']}...", 'info', (n + min(1, share)) / count)
        progress('')
        if item['key'] == suite_keep.UTAH:
            setup.put_colours_back(root)
            return
        suite_keep.again(root, item['recipe'], get_index=lambda: suite._index_for_job(root),
                         style_dir=suite._pref('style_dir', ''), progress=progress, cancelled=self._stop.is_set,
                         build_roots=[b.root for b in c.builds.all()], known_index=suite._known_index)

    def after_failed_install(self, root):
        """In the Mods job, after an install failed and its files went back: the scorebug and the Utah team colours that
        came off for it are made again at once (the player's wish); any other edit stays on the notice for its button.
        Returns (labels put back, labels that could not be)."""
        suite = self.ctl.parts['suite']
        self._stop.clear()
        suite._stop.clear()
        wanted = [i for i in self._items(root) if i['key'] in ('scorebug', suite_keep.UTAH) and not i['cannot']]
        done, failed = [], []
        for n, item in enumerate(sorted(wanted, key=lambda i: i['when'])):
            try:
                if n == 0:
                    suite._ensure_oodle_job()
                self._make_again(root, item, n, len(wanted))
            except (SuiteError, Cancelled, OSError) as err:
                failed.append(item['label'])
                self._why[item['key']] = str(err)
                self.ctl.host.log(f"Not put back after the failed install: {item['label']}: {err}")
                continue
            done.append(item['label'])
            self.ctl.host.log(f"Put back after the failed install: {item['label']}")
            suite_keep.save_notice(root, [i for i in suite_keep.load_notice(root)['items'] if i['key'] != item['key']])
            if item['key'] == 'scorebug':
                self._tell_scorebug(suite, item['recipe'])
        if done:
            suite._refresh_after_write()
        self.ctl.changed('putback')
        return done, failed

    @staticmethod
    def _tell_scorebug(suite, recipe):
        from . import suite_scorebug
        settings = suite_scorebug.from_settings_string(recipe['style'], recipe['settings'])
        suite._remember_in_game('custom', recipe['style'], settings.changed_count, recipe['settings'],
                                suite_scorebug.MSG_IN_GAME_KNOWN.format(name=suite_scorebug.style_name(recipe['style']),
                                                                        n=settings.changed_count))
