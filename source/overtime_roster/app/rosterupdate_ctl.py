"""The Patch tab's Roster update card: today's NHL rosters and lines put into the open roster, through nhl24_core's
update_options, preview_update and apply_update (docs/CORE24.md "Update to today's NHL").

    Check   downloads and compares. Nothing changes.
    Apply   makes the changes that are ticked, in the open roster, as one step for Undo.
    Save    is the app's own Save (save_ctl.py): only it writes the roster.

Two modes only: `Roster update` (moves, lines, numbers and so on) and `Roster + ratings` (the same roster update plus
the calibrated Ratings Model for every NHL and AHL player in the open roster). Nothing is looked up
at the app's start, only when the player presses Check. The download runs on a copy of the roster read for it alone, so
ctl.lock is free and the window stays alive; the comparison with the open roster (under a second) then works from what
was downloaded. docs/CONTRACT.md.
"""
import datetime
import json
import os
import re
import threading
import time

import nhl24_core as core
from nhl24_core.centre_ice import base_tag

from . import paths, roster_trial, settings, update_file, update_together
from .registry import Part
from .shell import friendly_date

ELSEWHERE = 'Other clubs'
WORDS = {'moves': 'on the move', 'create': 'new', 'releases': 'leaving', 'numbers': 'numbers', 'letters': 'letters',
         'lines': 'lines', 'ahl': 'AHL moves', 'ahl_create': 'new in the AHL', 'contracts': 'contracts',
         'ratings': 'rating changes'}

PLAIN = {'network': "Today's NHL rosters could not be downloaded. Check the internet connection, then try again. Nothing was "
                    'changed.',
         'saved': 'NHL.com could not be reached. The opened update file was kept. Check the internet connection, then try '
                  'again.',
         'format': "NHL.com changed its pages, so this version of the app cannot read today's rosters. Nothing was changed."}


BASES_FILE = 'bases.json'      # in the app's rosterupdate folder; keyed '<build>/<slot>'


DOWNLOAD = .9       # how much of the bar the download is; comparing, changing and saving are the rest


class Stopped(Exception):
    """The player pressed Cancel."""


class RosterUpdateCtl(Part):
    SLICES = {'rosterupdate': 'view', 'rosterupdate_list': 'list_view', 'rosterupdate_ratings': 'ratings_view'}
    CALLS = {'rosterupdate_check': 'check', 'rosterupdate_cancel': 'cancel', 'rosterupdate_option': 'set_option',
             'rosterupdate_mode': 'set_mode', 'rosterupdate_club': 'pick_club', 'rosterupdate_pick': 'pick',
             'rosterupdate_take': 'take_conflict', 'rosterupdate_list': 'open_list',
             'rosterupdate_ratings': 'open_ratings', 'rosterupdate_apply': 'apply',
             'rosterupdate_run': 'run', 'rosterupdate_undo': 'undo',
             'rosterupdate_save_file': 'save_file', 'rosterupdate_use_file': 'use_file'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self._stop = threading.Event()
        self._bases_cache = None        # {place: {player id: base}}, read from bases.json on first use
        self._facts = (None, None)      # (the roster's state, what is in it)
        self.running = ''               # '' | 'check' | 'apply'
        self.file = None                # active .otroster: {about, folder, pages, parts}
        self.pages = {}                 # (url, tag) -> the page records the last comparison used
        self.checked_date = ''          # ISO date of the last live check
        self.file_missing = []          # parts the active file lacks for the current options
        self._forget()

    def started(self):
        """Migrate old settings: the removed third `ci` mode becomes `Roster + ratings`; stale old-mode keys are
        dropped; the old AHL-off defaults become AHL clubs + new AHL players on."""
        p = self._prefs()
        if not isinstance(p, dict) or not p:
            return
        unsaved = False
        if 'bases' in p:                # the bases live in their own file (settings.json stayed 480 KB with them)
            old = p.get('bases')
            if isinstance(old, dict):
                merged = self._merge_bases(old, self._load_bases_file())
                self._bases_cache = merged      # what the next Check reads, whether or not the file could be written
                if self._save_bases_file(merged):
                    p = {k: v for k, v in p.items() if k != 'bases'}
                    self.ctl.remember(rosterupdate=p)
                else:
                    unsaved = True     # the anchors stay in settings.json, and the next start tries again
            else:
                p = {k: v for k, v in p.items() if k != 'bases'}
                self.ctl.remember(rosterupdate=p)
        keep = {'mode', 'options', 'done', 'version'} | ({'bases'} if unsaved else set())
        stale = bool(set(p) - keep)
        old_version = p.get('version') or 1
        if old_version < 2:
            opts = dict(p.get('options') or {})
            opts['ahl'] = True
            opts['ahl_create'] = True
            p = {**p, 'options': opts, 'version': 2}
            stale = True
        if p.get('mode') == 'ci' or stale:
            opts = dict(p.get('options') or {})
            if p.get('mode') == 'ci':
                opts['ratings'] = True
            clean = {k: v for k, v in p.items() if k in keep}
            self.ctl.remember(rosterupdate={**clean, 'version': 2,
                                            'mode': 'ratings' if p.get('mode') == 'ci' else self.mode(),
                                            'options': opts})

    def _forget(self):
        self.plan = None                # the last comparison (preview_update's Update, and `when`, `state`)
        self.together = None            # the prospects plan made on a copy after the roster update
        self.skip, self.take = set(), set()
        self.applied = None             # {id, count, failed, saved, before} of the update made in this roster
        self.problem = ''
        self.listing = None             # the club whose changes are shown
        self.ratings_open = False       # the ratings window is open
        self._unsaved_bases = {}        # {edit id: (session, the place's bases after it)}: kept once it is saved
        self._at = (None, '')           # the open roster and the place it is saved in

    def _push(self):
        self.ctl.changed('rosterupdate', 'rosterupdate_list', 'rosterupdate_ratings', 'patch')

    def roster_changed(self):
        self._forget()
        self._push()

    def roster_saved(self):
        """The open roster was written: keep what goes with the update in it."""
        with self.ctl.lock:
            self._settle_bases(self.ctl.session)
            self._note_saved()

    def tab_shown(self):
        """The Patch tab shows: a comparison made before other edits is made again, from what was downloaded."""
        c = self.ctl
        with c.lock:
            old = bool(self.plan and c.session and self.plan['state'] != self._state())
        if old and not c.busy:
            self._look(False)

    # --- what is remembered
    def _prefs(self):
        return self.ctl.prefs.get('rosterupdate') or {}

    def _remember(self, **kv):
        self.ctl.remember(rosterupdate={**self._prefs(), **kv})

    def options(self):
        p = self._prefs()
        kept = p.get('options') or {}
        legacy_ci = p.get('mode') == 'ci'
        return {o['key']: True if (legacy_ci and o['key'] == 'ratings') else bool(kept.get(o['key'], o['default']))
                for o in core.update_options()}

    def mode(self):
        p = self._prefs()
        m = p.get('mode')
        if m == 'ci':                     # old third mode: treated as Roster + ratings during migration
            return 'ratings'
        if m in ('roster', 'ratings'):
            return m
        opts = p.get('options') or {}
        return 'ratings' if opts.get('ratings') else 'roster'

    def set_mode(self, value):
        if value not in ('roster', 'ratings'):
            return {'error': 'There is no such mode.'}
        if self.ctl.busy:
            return self._refuse(f'Wait for this to finish first: {self.ctl.busy}')
        old = self.mode()
        if old == value:
            self._push()
            return None
        opts = self.options()
        opts['ratings'] = (value == 'ratings')
        self._remember(mode=value, options=opts)
        self.skip, self.take = set(), set()
        self.problem = ''
        # Roster + ratings needs stats the other mode never downloaded; never fetch on a mode change.
        # Drop the old comparison so the player presses Check (the one user-triggered fetch).
        self.plan = None
        self.together = None
        self._push()
        return None

    def _state(self):
        """What tells one state of the open roster from another. Under ctl.lock."""
        s = self.ctl.session
        return id(s), tuple(e['id'] for e in s.roster.edits())

    @staticmethod
    def _place(session):
        return f'{session.build_id}/{session.slot}'

    # --- rating bases: the rating each player had before the ratings model first wrote his new one, per slot
    def _bases(self, session):
        """{str(player id): {start, prior_g, S, season, written, since, grow, who}} remembered for this roster: what is
        saved, and what the updates in it that are not saved yet wrote. An update taken back counts for nothing, or the
        next Check would read the old ratings as the player's own edits. Under ctl.lock."""
        self._settle_bases(session)
        out = self._all_bases().get(self._place(session)) or {}
        if self._unsaved_bases:
            here = {e['id'] for e in session.roster.edits()}
            for ident, (owner, bases) in sorted(self._unsaved_bases.items()):
                if owner is session and ident in here:
                    out = bases
        return dict(out)

    def _settle_bases(self, session):
        """Carry the bases along when the open roster was saved as a new one, and keep those of updates that are saved
        now. Under ctl.lock."""
        if session is None:
            return
        place, (owner, was) = self._place(session), self._at
        self._at = session, place
        moved = owner is session and was != place
        if not moved and not self._unsaved_bases:
            return
        all_bases = dict(self._all_bases())
        changed = False
        if moved and all_bases.get(was):
            all_bases[place] = dict(all_bases[was])
            changed = True
        if self._unsaved_bases:
            here = {e['id'] for e in session.roster.edits()}
            waiting = {e['id'] for e in session.pending()}
            for ident, (mine, bases) in sorted(self._unsaved_bases.items()):
                if mine is session and ident in here and ident not in waiting:
                    all_bases[place] = bases
                    del self._unsaved_bases[ident]
                    changed = True
        if changed:
            self._store_bases(all_bases)

    def _store_bases(self, all_bases):
        self._bases_cache = all_bases
        if not self._save_bases_file(all_bases):
            self.ctl.host.log('Rating anchors could not be saved to rosterupdate/bases.json; they stay in memory.')

    @staticmethod
    def _merge_bases(old, new):
        """Per player, the newer file's entry wins; a place never loses the anchors only the other side has."""
        merged = {k: dict(v) for k, v in old.items() if isinstance(v, dict)}
        for place, here in new.items():
            if isinstance(here, dict):
                merged[place] = {**merged.get(place, {}), **here}
        return merged

    def _all_bases(self):
        if self._bases_cache is None:
            self._bases_cache = self._load_bases_file()
        return self._bases_cache

    @staticmethod
    def _bases_path():
        return paths.app_dir('rosterupdate', BASES_FILE)

    def _load_bases_file(self):
        try:
            with open(paths.app_path('rosterupdate', BASES_FILE), encoding='utf-8') as f:
                v = json.load(f)
            return v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_bases_file(self, all_bases):
        return settings.save_text(settings.dumps(all_bases), self._bases_path())

    def _drop_deleted_slots(self, session, all_bases, keep_place):
        """Remove the bases of this build's slots that no longer exist on disk.  Only when the slot list could be read
        and holds the open slot, so a missing folder never wipes anything.  Mutates `all_bases` (the caller saves)."""
        try:
            build = self.ctl.builds.get(session.build_id)
            slots = {x['slot'] for x in core.list_slots(build.save_dir)} if build else set()
        except Exception:
            return False
        if session is None or session.slot not in slots:
            return False
        prefix = f'{session.build_id}/'
        gone = [k for k in all_bases if k.startswith(prefix) and k != keep_place and k[len(prefix):] not in slots]
        for place in gone:
            del all_bases[place]
        return bool(gone)

    def _keep_bases(self, session, rows, skip=(), prune=False, edit=None):
        """Remember the bases after a Ratings Model apply: a player's first-seen start is kept across weekly re-runs
        while the entry still belongs to the same player (`who`), also after a hand edit or a Franchise move.
        `prune`: `rows` is the whole plan, so entries for players that are no longer in the roster are dropped.
        `edit`: the update that wrote the ratings; they are kept once it is saved. Under ctl.lock."""
        skipped = {str(x) for x in skip}
        all_bases = dict(self._all_bases())
        place = self._place(session)
        was = all_bases.get(place) or {}
        here = dict(was if edit is None else self._bases(session))
        dropped = False
        if prune and rows:
            alive = {str(r.get('id')) for r in rows}
            here = {k: v for k, v in here.items() if k in alive}
            dropped = RosterUpdateCtl._drop_deleted_slots(self, session, all_bases, place)
        for r in rows or ():
            if r.get('status') != 'change' or r.get('id') is None or f"rating:{r['id']}" in skipped:
                continue
            k = str(r['id'])
            prev = here.get(k) if isinstance(here.get(k), dict) else {}
            who = base_tag(r.get('nhl_id'), r.get('name'))
            valid = 'start' in prev and prev.get('who', who) == who and not r.get('restart')    # his first-seen start stays, however his rating moved
            base_start = prev.get('start') if valid else r.get('overall')
            here[k] = {'start': base_start, 'prior_g': dict(r.get('groups') or {}),
                       'written': r.get('new_overall'), 'league': r.get('league', ''),
                       'S': r.get('S'), 'season': r.get('season', ''), 'who': who}
            if r.get('held'):
                here[k]['held'] = True
            if valid:                           # the same first-seen start: its growth flag and season stay
                for key in ('grow', 'since'):
                    if key in prev:
                        here[k][key] = prev[key]
            else:
                if r.get('grow') is False or r.get('restart'):
                    here[k]['grow'] = False    # the roster was shown to be current when he was first rated: no growth
                here[k]['since'] = r.get('season', '')   # the season the start was first seen in
        if edit is not None:
            self._unsaved_bases[edit] = session, here
            if dropped:                 # slots that are gone from the disk
                self._store_bases(all_bases)
        elif dropped or here != was:
            all_bases[place] = here
            self._store_bases(all_bases)

    # --- looking
    def check(self, together=''):
        """Download today's rosters (and stats in Roster + ratings mode) and compare the open roster with them. With
        `together='all'` and the prospects update switched on, also compare prospects on a copy after the roster update."""
        return self._look(True, together=(together == 'all'))

    # --- update files ----------------------------------------------------------------------------------------------------
    @staticmethod
    def _needed_parts(options):
        parts = {'nhl'}
        if options.get('create') or options.get('ratings'):
            parts.add('stats')
        if options.get('ratings'):
            parts |= {'stats', 'seasons', 'edge', 'moneypuck', 'ahl_stats'}
        if options.get('lines') or options.get('releases'):
            parts.add('lines')
        if options.get('letters'):
            parts.add('letters')
        if options.get('ahl') or options.get('releases'):
            parts.add('ahl')
        return parts

    def _update_file_missing(self, options):
        if not self.file:
            return []
        return sorted(self._needed_parts(options) - set(self.file['parts']))

    def _file_pages(self):
        pages = dict(self.pages)
        if self.file:
            pages.update(self.file.get('pages') or {})
        pp = self.ctl.parts.get('prospectupdate')
        if pp is not None:
            pages.update(getattr(pp, 'pages', {}) or {})
        if self.together:
            pages.update(self.together.get('pages') or {})
        return pages

    def _clear_file(self):
        if self.file:
            update_file.drop(self.file.get('folder'))
        self.file = None
        self.file_missing = []
        self.pages = {}

    def _set_file(self, info):
        old = self.file
        self.file = info
        if old and old.get('folder') and old['folder'] != info['folder']:
            update_file.drop(old['folder'])
        self.pages = dict(info['pages'])

    def save_file(self, folder=''):
        """Save the pages the last check(s) used as an .otroster file in a folder (a job)."""
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        pages = self._file_pages()
        if not pages:
            return self._refuse('Press Check first, then save this update as a file.')
        if folder is None or folder == '':
            picked = c.host.pick(True, '')
            if picked is None:
                return {'type': True}
            if not picked:
                return {'cancelled': True}
            folder = picked
        folder = str(folder).strip().strip('"')
        if not os.path.isabs(folder) or not os.path.isdir(folder):
            return self._refuse('That folder is not there. Pick another one.')
        date = self.file['about']['date'] if self.file else (self.checked_date or datetime.date.today().isoformat())

        def work():
            return update_file.save(folder, pages, date)

        def done(path):
            c.host.log(f'Saved the update file: {path}')
            c.say(f'Saved {os.path.basename(path)}.', 'good')
        c.job('Saving the update file...', work, done, expected=(update_file.UpdateFileError,))
        return None

    def use_file(self, path=''):
        """Open an .otroster file, unpack it into its own app folder and run its check with refresh=False."""
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        if path is None or path == '':
            picked = c.host.pick(False, '', ('Overtime roster updates (*.otroster)', 'All files (*.*)'))
            if picked is None:
                return {'type': True}
            if not picked:
                return {'cancelled': True}
            path = picked
        path = str(path).strip().strip('"')

        def work():
            return update_file.open_file(path)

        def done(info):
            self._set_file(info)
            when = update_file.date_text(info['about']['date'])
            c.host.log(f'Opened update file from {when}.')
            c.say(f'From your file, {when}.', 'good')
            if 'nhl' in info['parts']:
                self._look(False)
            else:
                pp = c.parts.get('prospectupdate')
                if pp is not None and 'prospects' in info['parts']:
                    pp.check()
                else:
                    c.say('That update file has no pages this app can use.', 'caution')

        def failed(message):
            c.say(message, 'bad')
        c.job('Reading the update file...', work, done, failed, expected=(update_file.UpdateFileError,))
        return None

    @staticmethod
    def _only_saved_nhl(sources):
        return any(isinstance(x, dict) and x.get('key') == 'nhl' and x.get('saved') for x in (sources or ()))

    def _look(self, fresh, together=False):
        c = self.ctl
        with c.lock:
            session, folder = c.session, c.session.folder if c.session else ''
            if session is not None:
                options = self.options()
                bases = self._bases(session)
        if session is None:
            return self._refuse('Pick a roster in Settings first.')
        if not any(options.values()):
            return self._refuse('Switch on at least one part of the update first.')
        active = None if fresh else self.file
        self.file_missing = self._update_file_missing(options) if active else []
        pages = {}
        pp = c.parts.get('prospectupdate')
        want_together = bool(together and pp is not None and pp.enabled())

        def progress(text, done, total):
            if self._stop.is_set():
                raise Stopped
            c.say(f'{text}...', 'info', DOWNLOAD * done / total if total else -1)

        def work():
            try:
                sources = None
                if fresh:
                    sources = core.open_folder(folder).preview_update(
                        options, refresh=True, progress=progress, bases=bases, used=pages)['sources']
                    if self.file and self._only_saved_nhl(sources):
                        raise core.SyncError(PLAIN['saved'], 'saved')
                    self.checked_date = datetime.date.today().isoformat()
                    self._clear_file()
                    self.pages = dict(pages)
                    c.say('Comparing the roster...', 'info', DOWNLOAD)
                with c.lock:
                    self._compare(session, options, sources)
                    self.together = None
                    twin = None
                    if fresh and want_together:
                        twin, _made = update_together.twin_after_roster(
                            session.roster, skip=sorted(self.skip), take=sorted(self.take))
                if twin is not None:
                    pages2 = {}
                    try:
                        res = pp.plan_for(twin._world, pages2, cancel=self._stop)
                    except (core.CoreError, ValueError) as err:
                        # the roster plan already stands; show the prospects problem beside it
                        with c.lock:
                            self.together = {'plan': None, 'pages': {}, 'from_file': '',
                                             'state': self._state(), 'problem': ' '.join(str(err).split('\n'))}
                        return True
                    if res.get('cancelled'):
                        return False
                    with c.lock:
                        self.together = {'plan': res['plan'], 'pages': res.get('pages') or {},
                                         'from_file': res.get('from_file') or '', 'state': self._state()}
                return True
            except Stopped:
                return False
            except core.SyncError as err:       # the core's own text, with the technical part, goes to error.log
                raise core.SyncError(PLAIN.get(err.code, str(err)), err.code) from err

        def done(good):
            self._end()
            if not good:
                c.say('Cancelled. Nothing was changed.')
            elif fresh:
                n = len(self.plan['changes']) + len(self.plan['conflicts'])
                pr = update_together.prospect_count(self.together['plan']) if self.together else 0
                if self.together:
                    bits = ([_count(n, 'roster change')] if n else []) + ([_count(pr, 'prospect')] if pr else [])
                    c.say(f"{session.name}: " + (', '.join(bits) + " from today's NHL." if bits else
                          "nothing to change today."), 'good')
                else:
                    c.say(f"{session.name}: {_count(n, 'difference')} from today's NHL." if n else
                          f"{session.name} has today's NHL rosters already.", 'good')
            elif self.file:
                n = len(self.plan['changes']) + len(self.plan['conflicts'])
                c.say(f"{session.name}: {_count(n, 'difference')} from your file." if n else
                      f"{session.name} has the same rosters as your file.", 'good')
        return self._job('check', "Getting today's NHL rosters..." if fresh else 'Comparing the roster...', work, done)

    def _compare(self, session, options, sources=None):
        """Compare the open roster with what is downloaded. Under ctl.lock, in a job."""
        active = self.file
        extra = {'cache': active['folder'], 'today': datetime.date.fromisoformat(active['about']['date'])} if active else {}
        used = {}
        plan = session.roster.preview_update(options, refresh=False, bases=self._bases(session), used=used, **extra)
        if used:
            self.pages = dict(used)
        if active:
            self.file_missing = self._update_file_missing(options)
            for part in self.file_missing:
                line = f"The file has no {update_file.PART_LABELS.get(part, part)} part; those changes are left out."
                if line not in plan['notes']:
                    plan['notes'].append(line)
            day = datetime.date.fromisoformat(active['about']['date'])
            when = datetime.datetime.combine(day, datetime.datetime.now().time()).timestamp()
        else:
            self.file_missing = []
            when = time.time()
        plan['sources'] = sources or (self.plan or {}).get('sources') or plan['sources']
        plan['when'], plan['state'] = when, self._state()
        self.plan = plan

    def _leave_the_rest(self, skipped):
        """After an update with unticked rows, what is still different is what the player left out, or follows from it
        (the fill-in who would go again, a number that is free again). All of it stays unticked. Under ctl.lock."""
        if skipped:
            self.skip |= {x['key'] for x in self.plan['changes']}

    def _job(self, kind, text, work, done, on_failed=None):
        c = self.ctl

        def failed(message):
            self.problem = message
            if on_failed is not None:
                on_failed(message)
            self._end()
            c.say(message, 'bad')
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        self._stop.clear()
        self.problem, self.running = '', kind
        try:
            c.job(text, work, done, failed, expected=(core.CoreError,))
        except BaseException:
            self.running = ''
            raise
        return None

    def _end(self):
        self.running = ''
        self._push()

    def cancel(self):
        self._stop.set()

    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        return {'error': why}

    # --- what to change
    def set_option(self, key, on):
        """A switch of the update. With a comparison on the page it is made again, without a new download."""
        if key == 'ratings':
            return self.set_mode('ratings' if on else 'roster')
        options = self.options()
        if key not in options:
            return {'error': 'There is no such switch.'}
        if self.ctl.busy:
            return self._refuse(f'Wait for this to finish first: {self.ctl.busy}')
        options[key] = bool(on)
        self._remember(options=options)
        self.together = None
        if self.plan and any(options.values()):
            return self._look(False)
        self.plan = None
        self._push()
        return None

    def _club_keys(self, code):
        return {x['key'] for x in self.plan['changes'] if x['team'] == code} if self.plan else set()

    def pick_club(self, code, on):
        keys = self._club_keys(code)
        self.skip = self.skip - keys if on else self.skip | keys
        self.together = None
        self._push()

    def pick(self, key, on):
        self.skip = self.skip - {key} if on else self.skip | {key}
        self.together = None
        self._push()

    def take_conflict(self, key, on):
        self.take = self.take | {key} if on else self.take - {key}
        self.together = None
        self._push()

    def open_list(self, code=None):
        self.listing = code
        self.ctl.changed('rosterupdate_list')

    def open_ratings(self, on=True):
        """Open the window that lists every player the ratings model looked at (or close it)."""
        self.ratings_open = bool(on)
        self.ctl.changed('rosterupdate_ratings')

    def _rating_rows(self):
        out = []
        for r in (self.plan or {}).get('ratings') or []:
            key = f"rating:{r['id']}"
            out.append({'key': key, 'id': r['id'], 'name': r['name'], 'team': r['team'],
                        'team_name': r.get('team_name', ''), 'position': r['position'], 'type': r.get('type', ''),
                        'league': r.get('league', ''), 'overall': r['overall'], 'new_overall': r['new_overall'],
                        'confidence': r['confidence'], 'reason': r['reason'], 'status': r.get('status', ''),
                        'attrs': r['attrs'], 'groups': r.get('groups') or {}, 'notes': r.get('notes') or [],
                        'on': key not in self.skip})
        return out

    @staticmethod
    def _rating_counts(rows, plan=None):
        """Confidence counts and scope counts: NHL/AHL modelled, other leagues left unchanged, total evaluated."""
        rows = rows or []
        scope = (plan or {}).get('counts') or {}
        nhl = sum(1 for r in rows if r.get('league') == 'NHL')
        ahl = sum(1 for r in rows if r.get('league') == 'AHL')
        modeled = len(rows)
        outside = max(0, int(scope.get('ratings_outside', 0) or 0))
        total = max(modeled + outside, int(scope.get('ratings_total', 0) or 0))
        return {
            'high': sum(1 for r in rows if r['confidence'] == 'high'),
            'medium': sum(1 for r in rows if r['confidence'] == 'medium' and r.get('status') != 'skipped'),
            'low': sum(1 for r in rows if r['confidence'] == 'low' and r.get('status') != 'skipped'),
            'skipped': sum(1 for r in rows if r['confidence'] == 'skipped' or r.get('status') == 'skipped'),
            'changed': sum(1 for r in rows if r['attrs']),
            'nhl': nhl, 'ahl': ahl, 'modeled': modeled, 'nhl_ahl': modeled,
            'outside': outside, 'total': total,
        }

    def ratings_view(self):
        rows = self._rating_rows()
        rows.sort(key=lambda r: (0 if (r['status'] == 'change' or r['attrs']) else
                                 1 if r['confidence'] == 'high' else
                                 2 if r['status'] != 'skipped' else 3, r['team'], r['name']))
        counts = self._rating_counts(rows, self.plan)
        return {'open': bool(self.ratings_open and self.plan), 'rows': rows, 'counts': counts,
                'busy': bool(self.ctl.busy), 'when': friendly_date(self.plan['when']) if self.plan else ''}

    def _chosen(self):
        if not self.plan:
            return 0
        return (sum(x['key'] not in self.skip for x in self.plan['changes'])
                + sum(x['key'] in self.take for x in self.plan['conflicts']))

    # --- changing the open roster
    def apply(self, together=''):
        """Make the ticked changes in the open roster: one step for Undo, nothing written. With `together='all'` and a
        combined check, the roster edit is made first and the prospects edit second."""
        c = self.ctl
        with c.lock:
            session = c.session
            pp = c.parts.get('prospectupdate')
            use_together = bool(together == 'all' and self.together and self.plan and pp is not None
                                and pp.enabled() and self.together.get('state') == self._state())
            roster_chosen = self._chosen()
            p_plan = self.together['plan'] if use_together else None
            p_chosen = update_together.prospect_count(p_plan) if p_plan else 0
        if session is None or (not roster_chosen and not p_chosen):
            return self._refuse('There is nothing to apply. Press Check first.')
        skip, take = sorted(self.skip), sorted(self.take)

        def work():
            result = {'roster': None, 'prospects': None, 'res': None}
            with c.lock:
                applied_before = self.applied
                if roster_chosen:
                    made = c.edit(lambda r: r.apply_update(skip=skip, take=take), tab='patch', in_job=True)
                    if 'error' in made:
                        raise core.CoreError(made['error'])
                    result['roster'] = made
                    if made['changed']:
                        self.applied = {'id': made['edit_id'], 'count': sum(made['done'].values()),
                                        'failed': list(made['failed']), 'saved': False, 'before': None,
                                        'had_ratings': bool(made['done'].get('ratings')), 'when': time.time()}
                        if self.applied['had_ratings']:
                            self._keep_bases(session, (self.plan or {}).get('ratings'), skip, prune=True,
                                             edit=made['edit_id'])
                if p_chosen and p_plan and pp is not None:
                    try:
                        pmade = c.edit(lambda r: pp.edit_plan(r, p_plan), tab='patch', in_job=True)
                    except BaseException:
                        self._take_back_roster(session, result['roster'], applied_before)
                        raise
                    if 'error' in pmade:
                        self._take_back_roster(session, result['roster'], applied_before)
                        raise core.CoreError(pmade['error'])
                    result['prospects'] = pmade
                    result['res'] = pp.last_result
                    if pmade.get('changed'):
                        pp.applied = {'id': pmade.get('edit_id'), 'count': p_chosen}
                        pp.plan = None
                        pp.plan_state = None
                    else:
                        pp.applied = None
                options = self.plan['options'] if self.plan else self.options()
                self.together = None
                self._compare(session, options)
                self._leave_the_rest(skip)
            return result

        def done(result):
            self._end()
            made, pmade, res = result.get('roster'), result.get('prospects'), result.get('res')
            roster_n = sum(made['done'].values()) if made else 0
            p_n = (len(res.get('added') or []) + len(res.get('updated') or [])) if res else 0
            n = roster_n + p_n
            if not n:
                c.say('Nothing had to be changed.')
                return
            bad = (len(made['failed']) if made else 0) + (len((res or {}).get('failed') or []))
            c.say(f"{_count(n, 'change')} made in {session.name}. Press Save to keep them."
                  + (f" {_count(bad, 'change')} could not be made." if bad else ''), 'good')
        return self._job('apply', f'Updating {session.name}...', work, done)

    def run(self):
        """One click: compare with today's NHL (fresh download), apply the ticked changes and save the roster under a
        backup. Changes the player made by hand stay for review (not applied)."""
        c = self.ctl
        with c.lock:
            session = c.session
            if session is None:
                return self._refuse('Pick a roster in Settings first.')
            options = self.options()
            bases = self._bases(session)
        if not any(options.values()):
            return self._refuse('Switch on at least one part of the update first.')

        def progress(text, done, total):
            if self._stop.is_set():
                raise Stopped
            c.say(f'{text}...', 'info', DOWNLOAD * done / total if total else -1)

        def work():
            try:
                pages = {}
                sources = core.open_folder(session.folder).preview_update(
                    options, refresh=True, progress=progress, bases=bases, used=pages)['sources']
                if self.file and self._only_saved_nhl(sources):
                    raise core.SyncError(PLAIN['saved'], 'saved')
                self.checked_date = datetime.date.today().isoformat()
                self._clear_file()
                self.pages = dict(pages)
                c.say('Comparing the roster...', 'info', DOWNLOAD)
                with c.lock:
                    self._compare(session, options, sources)
                    plan = self.plan
                    chosen = self._chosen()
                    conflicts = sum(1 for x in plan['conflicts'] if x['key'] not in self.take)
                    if not chosen and self._waiting(session):       # made here before, and not saved then
                        return self._save_run(session, self.applied['count'], conflicts, len(self.applied['failed']))
                    if not chosen:
                        return {'chosen': 0, 'conflicts': conflicts, 'saved': False}
                    c.say('Changing the roster...', 'info', .94)
                    made = c.edit(lambda r: r.apply_update(skip=sorted(self.skip), take=sorted(self.take)),
                                  tab='patch', in_job=True)
                    c.say('Saving the roster...', 'info', .97)
                    if 'error' in made:
                        raise core.CoreError(made['error'])
                    if made['changed']:
                        self.applied = {'id': made['edit_id'], 'count': sum(made['done'].values()),
                                        'failed': list(made['failed']), 'saved': False, 'before': None,
                                        'had_ratings': bool(made['done'].get('ratings')), 'when': time.time()}
                        if self.applied['had_ratings']:
                            self._keep_bases(session, plan.get('ratings'), sorted(self.skip), prune=True,
                                             edit=made['edit_id'])
                    self._compare(session, options)
                    self._leave_the_rest(self.skip)
                    if not made['changed']:
                        return {'chosen': 0, 'conflicts': conflicts, 'saved': False, 'unchanged': True}
                    return self._save_run(session, sum(made['done'].values()), conflicts, len(made['failed']))
            except Stopped:
                return {'cancelled': True, 'saved': False}
            except core.SyncError as err:
                raise core.SyncError(PLAIN.get(err.code, str(err)), err.code) from err

        def done(result):
            if result.get('cancelled'):
                self._end()
                c.say('Cancelled. Nothing was changed.')
                return
            with c.lock:
                build = c.builds.get(session.build_id)
                self._note_saved()
            self._end()
            if result.get('trouble'):
                c.parts['save']._not_saved(result['trouble'], session, build, None)
                return
            if not result['saved']:
                n = result['conflicts']
                if result.get('unchanged'):
                    c.say('Nothing had to be changed.', 'good')
                elif n:
                    c.say(f"{session.name}: {_count(n, 'difference')} left for review (changed by you). Nothing was saved.",
                          'caution')
                else:
                    c.say(f"{session.name} has today's NHL rosters already.", 'good')
                return
            if build is not None:
                c.host.log(f'Saved {session.slot} of {build.name} after roster update.'
                           + (f" The one before it is in the backups folder: {result['backup']}." if result.get('backup') else ''))
            c.edited('rosters')
            text = f"Updated and saved {session.name}: {_count(result['chosen'], 'change')}."
            if result['conflicts']:
                text += f" {_count(result['conflicts'], 'change')} changed by you left for review."
            if result['failed']:
                text += f" {_count(result['failed'], 'change')} could not be made."
            text += ' In NHL 24 load it under Customize Rosters, then start a new Franchise or Season with it.'
            c.say(text, 'good')

        def failed(message):
            self.problem = message
            self._end()
            c.say(message, 'bad')
        self._stop.clear()
        self.problem, self.running = '', 'run'
        try:
            c.job(f'Updating {session.name}...', work, done, failed, expected=(core.CoreError,))
        except BaseException:
            self.running = ''
            raise
        return None

    def _take_back_roster(self, session, made, applied_before):
        """A prospects edit failed after the roster edit was made: undo the roster edit, so an error means nothing
        changed and the old comparison still stands. Under ctl.lock."""
        if not (made and made.get('changed')):
            return
        if session.can_undo:
            session.undo()
        for name in ('_undone', 'undone'):
            undone = getattr(session.roster, name, None)
            if isinstance(undone, list):
                undone.clear()          # a change taken back for an error cannot be done again
        places = getattr(session, 'places', None)
        if isinstance(places, dict):
            places.pop(made.get('edit_id'), None)
        self._unsaved_bases.pop(made.get('edit_id'), None)
        self.applied = applied_before
        self.ctl.edited()

    def _waiting(self, session):
        """The update made here is in the open roster and not saved yet. Under ctl.lock."""
        return bool(self.applied) and any(e['id'] == self.applied['id'] for e in session.pending() if not e['undone'])

    @staticmethod
    def _save_run(session, chosen, conflicts, failed):
        try:
            result = session.save()
        except core.SaveError as err:           # the Save bar's own question or box says what can be done
            return {'saved': False, 'trouble': err}
        return {'chosen': chosen, 'conflicts': conflicts, 'saved': True, 'backup': result.get('backup'), 'failed': failed}

    def _can_undo(self):
        """The update is the newest edit and is not saved yet. Under ctl.lock."""
        s = self.ctl.session
        if not (s and self.applied and s.can_undo):
            return False
        live = [e['id'] for e in s.pending() if not e['undone']]
        return bool(live) and live[-1] == self.applied['id']

    def undo(self):
        """Take the whole update back."""
        c = self.ctl
        with c.lock:
            if c.busy or not self._can_undo():
                return self._refuse('The update is not the newest edit, or it is saved already.')
            reply = c.parts['save'].undo()
        if reply.get('error'):
            return reply
        self.applied = None
        return self._look(False)

    def _note_saved(self):
        """Remember when this roster was last updated, once the player saved the update. Under ctl.lock."""
        s, mine = self.ctl.session, self.applied
        if not (s and mine):
            return
        here = {e['id'] for e in s.roster.edits()}
        waiting = {e['id'] for e in s.pending()}
        kept = dict(self._prefs().get('done') or {})
        place = self._place(s)
        if not mine['saved'] and mine['id'] in here and mine['id'] not in waiting:
            mine.update(saved=True, before=kept.get(place))
            kept[place] = {'when': time.time(), 'count': mine['count']}
        elif mine['saved'] and mine['id'] not in here and not waiting:      # taken back, and saved like that
            kept.pop(place, None)
            if mine['before']:
                kept[place] = mine['before']
            self.applied = None
        else:
            return
        self._remember(done=kept)

    # --- the page
    def next_step(self):
        """What Enter does on the tab: 'check', 'apply' or ''."""
        with self.ctl.lock:
            if self.ctl.session is None or self.ctl.busy:
                return ''
            return 'apply' if self._chosen() else '' if self.applied and not self.applied['saved'] else 'check'

    def _together_view(self):
        with self.ctl.lock:
            tog = self.together
            if not tog or not self.plan or tog.get('state') != self._state():
                return None
            plan = tog.get('plan') or {}
            pp = self.ctl.parts.get('prospectupdate')
            if not (pp is not None and pp.enabled()):
                return None
        changes = [{'key': c.get('key'), 'action': c.get('action'), 'name': c.get('name', ''),
                    'position': c.get('position', ''), 'team': c.get('team', ''), 'text': c.get('text', ''),
                    'reason': c.get('reason', '')}
                   for c in plan.get('changes') or [] if c.get('action') in ('add', 'update')]
        return {'chosen': update_together.prospect_count(plan), 'counts': plan.get('counts') or {},
                'changes': changes, 'skipped': plan.get('skipped') or [],
                'classes': plan.get('classes') or [], 'from_file': tog.get('from_file') or '',
                'live': bool(plan.get('live')), 'problem': tog.get('problem') or '',
                'warnings': [x for x in (plan.get('live_problem'), *(plan.get('live_notes') or ())) if x]}

    def view(self):
        c = self.ctl
        with c.lock:
            s = c.session
            self._settle_bases(s)
            self._note_saved()
            options = self.options()
            m = self.mode()
            mode = {'ratings': m == 'ratings'}
            file_info = None
            if self.file:
                about = self.file['about']
                file_info = {'date': about['date'], 'when': update_file.date_text(about['date']),
                             'parts': list(self.file['parts']),
                             'missing': [update_file.PART_LABELS.get(p, p) for p in self.file_missing]}
            out = {'roster': {'id': s.slot, 'name': s.name, 'place': s.label} if s else None, 'busy': bool(c.busy),
                   'file': file_info, 'can_save_file': bool(self._file_pages()),
                   'run': {'kind': self.running, 'can_cancel': self.running in ('check', 'run')} if self.running else None,
                   'mode': mode,
                   'switches': [{'key': o['key'], 'title': o['label'], 'sub': o['note'], 'source': o['source'],
                                 'on': options[o['key']] and (o['key'] != 'ahl_create' or options['ahl']),
                                 'locked': o['key'] == 'ahl_create' and not options['ahl']}
                                for o in core.update_options() if o['key'] != 'ratings']}
            if s is None:
                return out
            waiting = self._waiting(s)
            together = self._together_view()
            return {**out, 'state': self._words(s, waiting), 'plan': self._plan_view(), 'chosen': self._chosen(),
                    'together': together,
                    'chosen_all': self._chosen() + (together['chosen'] if together else 0),
                    'waiting': waiting, 'done': self._done(waiting), 'can_undo': self._can_undo(), 'unsaved': len(s.pending()), 'now': self._now(s, waiting),
                    'failed': self.applied['failed'][:20] if self.applied else []}

    def _done(self, waiting):
        """The words beside Update & save while the last comparison leaves it nothing to do, else ''. A new comparison,
        an edit, an undo, another mode or another roster opens the button again. Under ctl.lock."""
        p = self.plan
        if self.running or self.problem or not p or p['changes'] or self._chosen() or p['state'] != self._state():
            return ''
        if self.together and self.together.get('state') == self._state() \
                and update_together.prospect_count(self.together.get('plan')):
            return ''
        if waiting:
            return 'Press Save to keep the update.'
        if self.applied and self.applied['saved']:
            text = f"Roster updated at {_clock(self.applied['when'])}."
        else:
            text = f"Checked at {_clock(p['when'])}."
        if p['conflicts']:
            text += f" {_count(len(p['conflicts']), 'change')} of yours left as you made {'it' if len(p['conflicts']) == 1 else 'them'}."
        return text

    def _words(self, s, waiting):
        if self.running == 'check':
            text = ("Getting today's NHL rosters and stats. Nothing is changed."
                    if self.mode() == 'ratings' else "Getting today's NHL rosters. Nothing is changed.")
            return {'tone': 'info', 'text': text}
        if self.running in ('apply', 'run'):
            return {'tone': 'info', 'text': f'Updating {s.name}...'}
        if self.problem:
            return {'tone': 'bad', 'text': self.problem}
        if waiting:
            return {'tone': 'caution', 'text': f'{s.name} is updated here but not saved yet. The game sees it after Save.'}
        p = self.plan
        if not p:
            if self.mode() == 'ratings':
                return {'tone': '', 'text': "Press Update to compare with today's NHL and ratings. "
                                            'Nothing changes until you Apply.'}
            return {'tone': '', 'text': "Press Update to compare with today's NHL. Nothing changes until you Apply."}
        n = len(p['changes']) + len(p['conflicts'])
        if not n and p['state'] != self._state():      # an edit since: the comparison says nothing about it
            return {'tone': '', 'text': 'The roster was changed after the last comparison. Press Update again.'}
        if not n:
            return {'tone': 'good', 'text': f'{s.name} is up to date: already applied, no need to run it again.'}
        return {'tone': 'caution', 'text': f"{s.name}: {_count(n, 'difference')} from today's NHL. Apply makes the ticked ones."}

    def _plan_view(self):
        p = self.plan
        if not p:
            return None
        clubs = {t['code']: {'code': t['code'], 'name': t['name'], 'real': t['real'], 'matching': t['matching'],
                             'after': t['after'], 'counts': {}, 'total': 0, 'on': 0} for t in p['teams']}
        for x in p['changes']:
            club = clubs.setdefault(x['team'], {'code': x['team'], 'name': ELSEWHERE if not x['team'] else x['team'], 'real': 0,
                                                'matching': 0, 'after': 0, 'counts': {}, 'total': 0, 'on': 0})
            club['counts'][x['switch']] = club['counts'].get(x['switch'], 0) + 1
            club['total'] += 1
            club['on'] += x['key'] not in self.skip
        rows = []
        for club in clubs.values():
            club['text'] = ', '.join(f'{club["counts"][k]} {w}' if k != 'lines' else w
                                     for k, w in WORDS.items() if club['counts'].get(k))
            rows.append(club)
        options = core.update_options()
        ratings = self._rating_rows()
        rating_counts = self._rating_counts(ratings, p)
        counts_rows = [{'key': o['key'], 'title': 'Ratings Model' if o['key'] == 'ratings' else o['label'],
                        'n': p['counts'].get(o['key'], 0)} for o in options if p['counts'].get(o['key'])]
        return {'clubs': rows, 'total': len(p['changes']), 'when': friendly_date(p['when']),
                'counts': counts_rows,
                'conflicts': [{'key': x['key'], 'name': x['name'], 'team': x['team'], 'text': x['text'], 'reason': x['reason'],
                               'on': x['key'] in self.take} for x in p['conflicts']],
                'notes': p['notes'], 'sources': [{'name': x['name'], 'as_of': friendly_date(x['as_of']), 'saved': x['saved'],
                                                  'problem': re.sub(r' \([^()]*\)', '', x['problem'])} for x in p['sources']],
                'ratings': ratings, 'rating_counts': rating_counts,
                'old': p['state'] != self._state()}

    def _now(self, s, waiting):
        """What is in the open roster: counted from it, not from the last comparison."""
        state = self._state()
        if self._facts[0] != state:
            nhl = s.roster.teams('nhl')
            self._facts = state, {'clubs': len(nhl), 'nhl': sum(t['players'] for t in nhl),
                                  'free': s.roster.team(0)['team']['players'], 'all': s.roster.info().get('players', 0)}
        p, last = self.plan, (self._prefs().get('done') or {}).get(self._place(s))
        out = {**self._facts[1], 'waiting': waiting, 'updated': friendly_date(last['when']) if last else '',
               'updated_count': last['count'] if last else 0, 'left': None}
        if p:
            out['left'] = {'total': len(p['changes']) + len(p['conflicts']), 'when': friendly_date(p['when']),
                           'old': p['state'] != state, 'real': sum(t['real'] for t in p['teams']),
                           'matching': sum(t['matching'] for t in p['teams'])}
        return out

    def list_view(self):
        """The changes of one club (the window behind its name)."""
        with self.ctl.lock:
            if self.listing is None or not self.plan:
                return {'open': False}
            code = self.listing
            name = next((t['name'] for t in self.plan['teams'] if t['code'] == code), '') or code or ELSEWHERE
            return {'open': True, 'code': code, 'name': name, 'busy': bool(self.ctl.busy),
                    'rows': [{**{k: x[k] for k in ('key', 'switch', 'name', 'position', 'text', 'reason')},
                              'on': x['key'] not in self.skip} for x in self.plan['changes'] if x['team'] == code]}


def _clock(when):
    return time.strftime('%H:%M', time.localtime(when))


def _count(n, word):
    return f'{n:,} {word}' if n == 1 else f'{n:,} {word}s'
