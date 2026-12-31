"""The player's own changes, one by one, on Suite, Mods & restore: every edit Overtime wrote into this game folder and the
tuning in this build, each with its own Restore (suite_restore.py). docs/CONTRACT.md "Suite".

The list is part of the slice `suite_mods`. It comes from the undo list and the recipes beside it, which are quick to read.
Whether the history still fits the game files needs a look at every .toc file: that runs in its own thread, once for each
state of the files, and a Restore looks again.
"""
import os
import threading

from . import builds, configfile, paths, suite_engine, suite_gen4b, suite_keep, suite_restore, suite_texcat
from .registry import Part
from .suite_common import SuiteError

TUNER = 'tuner'
TUNER_FILE = 'nhl24.overtime.xml'           # tuner.py's, which is not imported before its page is opened
MSG_PART = '{n} of its pictures {are} under a newer change. {They} stay as they are now and stay in this list.'
MSG_TUNER = 'The numbers stay on the Tuner page, so Apply there puts them back.'


def _name(entry):
    return os.path.basename(entry.get('dir') or '')


def _things(entry, recipe):
    """What an edit is about, as far as the undo list tells: {picture name or kind}; empty when it does not."""
    if entry['kind'] == suite_keep.TEXTURES:            # not the ones that were in the game already
        return set((recipe or {}).get('pictures') or ()) - set((recipe or {}).get('same') or ())
    if entry['kind'] == 'centerice':
        slot = suite_keep._slot_name({'key': suite_keep.key_of(entry)})
        return {slot} if slot else set()
    return {'scorebug'} if entry['kind'] == 'scorebug' else set()


def _picture_name(slot):
    found = suite_texcat.classify(slot)
    team = suite_texcat.team_label(found['team']) if found['team'] else ''
    return f"{team}: {found['label']}" if team and team.lower() not in found['label'].lower() else found['label']


class ChangesCtl(Part):
    CALLS = {'suite_change_restore': 'restore'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self._seen = (None, None)           # (the state of the files, {edit: why it cannot be taken out alone, or ''})
        self._looking = None
        self._why = {}                      # edit -> why the last Restore did not work

    def build_changed(self):
        self._why = {}

    # --- does the history fit the files ----------------------------------------------------------------------------------
    @staticmethod
    def _state(root, entries):
        found = [root, tuple(map(_name, entries))]
        for _rel, path in [*suite_gen4b.list_tocs(root), *suite_gen4b.list_cas(root)]:
            st = os.stat(path)
            found.append((path, st.st_size, st.st_mtime_ns))
        return tuple(found)

    def _look(self, root, entries):
        """{edit: why not, or ''}, or None while a thread looks."""
        try:
            state = self._state(root, entries)
        except OSError:
            return None
        if self._seen[0] == state:
            return self._seen[1]
        if self.ctl.busy or self._looking == state:
            return None                     # a job changes the files, or somebody looks already
        self._looking = state

        def look():
            # A .toc file that is open for reading cannot be replaced: no job starts its work while this lock is held.
            found = None
            with self.ctl.reading:
                try:
                    if self.ctl.busy:
                        return                  # the page asks again, now or when the job is over
                    fits = {_name(e) for e in suite_restore.history(root)}
                    why = '' if fits else suite_restore.unfit(root)
                    found = {_name(e): '' if _name(e) in fits else suite_restore.why_not(root, e, why) for e in entries}
                except Exception as err:        # whatever it is, the page must not stay at "Checking..."
                    found = {_name(e): str(err) or suite_restore.MSG_OTHER for e in entries}
                finally:
                    if found is not None:
                        self._seen = state, found
                    self._looking = None
                    self.ctl.changed('suite_mods')
        threading.Thread(target=look, daemon=True, name='suite-changes').start()
        return None

    # --- the list --------------------------------------------------------------------------------------------------------
    def rows(self, root, entries):
        """For suite_mods: the changes, newest first."""
        out = [self._tuner_row()]
        try:
            edits = suite_keep.in_place(entries) if root else []
            fits = self._look(root, entries) if edits else {}
        except (SuiteError, OSError, KeyError, TypeError, ValueError):
            edits, fits = [], {}
        above = []                          # (what a newer edit is about, its label)
        for entry, recipe in reversed(edits):
            things, label, about = _things(entry, recipe), suite_keep.label_of(entry, recipe), self._about(entry, recipe)
            new = (recipe or {}).get('new_jersey')          # keeps its own name, not its picture's
            if len(about) == 1 and not (recipe or {}).get('what'):
                label, about = f'Picture: {about[0]}', []
            under = {t: name for about, name in reversed(above) for t in about & things}
            why, note = (fits or {}).get(_name(entry), ''), ''
            if not why and under and len(under) == len(things):
                why = suite_restore.MSG_COVERED.format(what=next(iter(under.values())))
            elif under:
                one = len(under) == 1
                note = MSG_PART.format(n=len(under), are='is' if one else 'are', They='It' if one else 'They')
            out.append({'id': _name(entry), 'kind': entry['kind'], 'label': label, 'when': entry['when'],
                        'pic': self._picture(entry, recipe), 'about': about, 'note': note,
                        'why': why, 'problem': self._why.get(_name(entry), ''), 'checking': fits is None, 'can': fits is not None and not why,
                        'new_jersey': self._jersey_said(new, _name(entry)) if new else ''})
            above.append((things, label))
        rows = [r for r in out if r]
        dirs = {_name(entry): entry['dir'] for entry, _recipe in edits}
        if any(os.path.isfile(os.path.join(d, 'kit-steps.json')) for d in dirs.values()):
            from . import newjersey_kit
            rows = newjersey_kit.one_line(rows, dirs)
        return rows

    @staticmethod
    def _about(entry, recipe):
        names = sorted({_picture_name(s) for s in (recipe or {}).get('pictures') or ()})
        return names[:4] + ([f'and {len(names) - 4} more'] if len(names) > 4 else [])

    @staticmethod
    def _picture(entry, recipe):
        """Where the page finds a small picture of the edit: the picture the player put in, when a browser can show it."""
        if not recipe:
            return ''
        if entry['kind'] == 'centerice':
            names = [recipe.get('image')]
        else:
            names = [n for spec in (recipe.get('pictures') or {}).values() for n in (spec['source'], *spec['layers'].values())]
        return next((f'edits/{n}' for n in names if n and suite_keep.shown_as(n)), '')

    def _jersey_said(self, record, ident):
        from . import suite_newjersey                  # only when there is one: it brings the Jerseys page's code
        return suite_newjersey.said(record, self.ctl.parts.get('suite'), ident)

    def _tuner_file(self):
        build = self.ctl.builds.current
        if build is None or build.id != builds.VRAM or not build.user_dir:
            return None, ''
        return build, os.path.join(build.user_dir, 'patches', TUNER_FILE)

    def _tuner_row(self):
        _build, path = self._tuner_file()
        try:
            when = os.stat(path).st_mtime if path else 0
        except OSError:
            return None
        return {'id': TUNER, 'kind': TUNER, 'label': 'Tuner changes', 'when': when, 'pic': '', 'about': [], 'note': '', 'why': '',
                'problem': self._why.get(TUNER, ''), 'checking': False, 'can': True} if when else None

    # --- Restore ---------------------------------------------------------------------------------------------------------
    def restore(self, ident):
        """Asks, then takes one change out."""
        c, suite = self.ctl, self.ctl.parts['suite']
        busy = suite._recheck_busy()
        if busy:
            return busy
        row = next((r for r in suite.mods_view()['changes'] if r['id'] == ident), None)
        if row is None:
            return suite._refuse(suite_restore.MSG_GONE)
        if not row['can']:
            return suite._refuse(row['why'] or 'The game files are being looked at. Try again in a moment.')
        go = self._run_tuner if ident == TUNER else lambda: self._run(row)
        lines = [f"{row['label']}."] + (
            ['The tuning is taken out of the build, so the next start of the game is without it.', MSG_TUNER] if ident == TUNER else
            ['What was in the game before this change comes back. Your other changes stay.',
             *filter(None, [row.get('new_jersey'), 'The colours that went in with it go back too.' if row.get('kit') else '',
                            row['note']])])
        return {'asked': c.shell.ask('Restore this change?', [*lines, 'The game must be closed.'],
                                     [('Restore', 'go', 'primary'), ('Cancel', 'cancel', 'plain')], {'go': go}, tone='caution')}

    def run_restore(self, label, name='', **what):
        """The job for one Restore, for this list and for the Teams page. `name`: the edit; or `what`: slot=..., for
        suite_restore.restore."""
        c, suite = self.ctl, self.ctl.parts['suite']
        busy = suite._recheck_busy()
        if busy:
            return busy

        def progress(text, done_n=None, total=None):
            c.say(f'{text}...', 'info', done_n / total if total and done_n is not None else -1)

        def work():
            root = suite._current_root()
            suite._ensure_oodle_job()
            live = suite_keep.live(root)['entries']
            teams = c.parts['teams']
            shown, follow = teams._now() is not None, suite._known_index(root) is not None
            done = suite_restore.restore(root, progress=progress, cancelled=suite._stop.is_set, known_index=suite._known_index,
                                         build_roots=[b.root for b in c.builds.all()], name=name, follow=follow, **what)
            kinds = {e['kind'] for e in live if _name(e) == name}
            if suite_keep.UTAH in kinds:
                c.parts['setup'].colours_restored(root)
            if 'scorebug' in kinds:
                suite.forget_in_game()
            return done, teams._reload(root, done) if shown else None

        def end(game=None):
            suite._refresh_after_write()
            if game:
                c.parts['teams']._take(game)
            c.changed('suite', 'suite_mods', 'suite_centerice', 'suite_scorebug', 'suite_textures', 'putback', 'setup', 'suite_team', 'suite_teams')

        def done(result):
            result, game = result
            if name:
                self._why.pop(name, None)
            end(game)
            if result.get('index'):             # the next read, on any page, need not build it again
                with c.lock:
                    suite._index_mem, suite._index_mem_key = result['index'], result['index_key']
            left = result['left']
            text = f'Restored: {label}.' + (f" {left} of its pictures {'is' if left == 1 else 'are'} under a newer change and "
                                            f"{'stays' if left == 1 else 'stay'} in the list." if left else '')
            c.host.log(text)
            c.say(text, 'good')

        def failed(message):
            if name:
                self._why[name] = str(message)
            end()
            c.host.log(f'Not restored: {label}: {message}')
            c.say(message, 'bad')
        return suite._job('restore', f'Restoring: {label}…', work, done, failed)

    def _run(self, row):
        if row.get('new_jersey') or row.get('kit'):     # the jersey comes off its team too, or a kit's other steps
            from . import suite_newjersey
            return suite_newjersey.undo(self.ctl.parts['suite'], row['id'])
        return self.run_restore(row['label'], name=row['id'])

    def _run_tuner(self):
        c = self.ctl
        build, path = self._tuner_file()
        self._why.pop(TUNER, None)
        try:
            with c.working('Taking the tuning out...'):
                _data, rev = configfile.load(path) if path else (None, '')
                if rev:
                    configfile.write(build, path, None, rev)
        except configfile.SettingsError as err:
            self._why[TUNER] = str(err)
            c.changed('suite_mods')
            return c.parts['suite']._refuse(str(err))
        c.host.log(f'Tuner: {path} was taken out')
        c.say(f'The tuning is out of the build. {MSG_TUNER}', 'good')
        c.changed('suite_mods', 'suite_tuner')
        return None
