"""The Patch page's one engine: Roster, Ratings, Ages and Prospects, each on or off, always in that order.

Everything happens on a trial copy of the open roster (update_together.twin) and ends in one save, so a step that fails,
or Cancel, leaves the open roster and the saves as they were. `check` is the same without the save. The steps are the
other parts' own: the roster update and the ratings model (one comparison of nhl24_core), ages_ctl's move and
prospectupdate_ctl's plan and edit; their switches, picked clubs and "changed by you" choices count here too.

Ages comes before Prospects because prospects made on real birth dates are redone differently once the others move.
So when Ages is ticked on a roster that has prospects from an earlier update, they are made again in the same run.
docs/CONTRACT.md "Patch engine".
"""
import datetime
import os
import tempfile
import threading
import time

import nhl24_core as core
from nhl24_core import players, prospect_data, slots, timeshift
from nhl24_core.update import CODES
from nhl24_core.world import World

from . import jobs, update_together
from .rosterupdate_ctl import PLAIN
from .registry import Part
from .session import title
from .shell import friendly_date

STEPS = ('roster', 'ratings', 'ages', 'prospects')
TITLES = {'roster': 'Roster', 'ratings': 'Ratings', 'ages': 'Ages', 'prospects': 'Prospects', 'save': 'Saving'}
RATINGS_SKIPPED = 'Ratings model skipped'
MUST_CHOOSE = 'This roster was patched before. Choose where to save it: a new roster or one you already have.'


class Stopped(Exception):
    """The player pressed Cancel."""


class Failed(Exception):
    def __init__(self, step, why):
        super().__init__(why)
        self.step, self.why = step, why


def _step(ident, chosen):
    return {'id': ident, 'title': TITLES[ident], 'status': 'waiting' if ident in chosen else 'skipped', 'count': 0,
            'warnings': [], 'rows': [], 'conflicts': [], 'text': ''}


def _warn(step, text, names=()):
    """Something left out, never a failure: the sentence, how many and who."""
    warning = {'text': text, 'count': len(names), 'names': list(names)}
    if warning not in step['warnings']:
        step['warnings'].append(warning)


# why a prospect is not in the plan when nothing is wrong
EXPECTED_SKIPS = ('NHL/AHL', 'left out of the draft pool', 'is after', 'only that record is used')


def _row(name, team, text, reason=''):
    return {'name': name, 'team': team, 'text': text, 'reason': reason}


def _plain(step):
    """A step's changes as text, for Copy."""
    if not step['rows']:
        return ''
    lines = [f"{r['name']}{' (' + r['team'] + ')' if r['team'] else ''}: {r['text']}" for r in step['rows']]
    return '\n'.join([f"{step['title']}: {len(lines):,}", *lines])


class PatchAllCtl(Part):
    SLICES = {'patchall': 'view'}
    CALLS = {'patchall_step': 'set_step', 'patchall_check': 'check', 'patchall_run': 'run', 'patchall_cancel': 'cancel',
             'patchall_undo': 'undo'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self._stop = threading.Event()
        self.running = ''           # '' | 'check' | 'run'
        self._starting = False      # between the busy check and c.job claiming c.busy
        self.report = None          # the last Check or run, and while one runs its progress
        self.last = None            # the last saved run, for Undo
        self._undone = None         # the same, taken back and not saved yet

    def roster_changed(self):
        self.report = self.last = self._undone = None
        self._push()

    def _push(self):
        self.ctl.changed('patchall')

    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        return {'error': why}

    def _prefs(self):
        return self.ctl.prefs.get('patchall') or {}

    # --- the ticks ----------------------------------------------------------------------------------------------------
    def _old_ticks(self):
        """A player from 0.2.0 keeps the cards their old switches meant: ratings and prospects only if they were on."""
        p = self.ctl.prefs
        out = {s: True for s in STEPS}
        if 'rosterupdate' in p:
            out['ratings'] = self.ctl.parts['rosterupdate'].mode() == 'ratings'
        if 'prospectupdate' in p:
            out['prospects'] = self.ctl.parts['prospectupdate'].enabled()
        return out

    def ticks(self):
        kept = self._prefs().get('steps')
        if kept:
            return {s: bool(kept.get(s, True)) for s in STEPS}
        return self._old_ticks()

    def set_step(self, step, on):
        if step not in STEPS:
            return self._refuse('There is no such step.')
        if self.ctl.busy:
            return self._refuse(f'Wait for this to finish first: {self.ctl.busy}')
        self.ctl.remember(patchall={**self._prefs(), 'steps': {**self.ticks(), step: bool(on)}})
        self._push()
        return None

    # --- what was done to this roster before (under ctl.lock) ---------------------------------------------------------
    def _done(self, session):
        return (self._prefs().get('done') or {}).get(self.ctl.parts['rosterupdate']._place(session)) or {}

    def _prospects_on_real_dates(self):
        """Prospects an earlier update put on Franchise's calendar in a roster that has real birth dates."""
        cal = self.ctl.parts['ages'].calendar()
        return cal.state == 'real' and timeshift.default_offset() in cal.others.values()

    def _had_prospects(self, session):
        return 'prospects' in self._done(session).get('steps', ()) or self._prospects_on_real_dates()

    def patched_before(self, session):
        ru = self.ctl.parts['rosterupdate']
        place = ru._place(session)
        return bool(self._done(session) or (ru._prefs().get('done') or {}).get(place) or ru._all_bases().get(place)
                    or self.ctl.parts['ages'].calendar().state in ('moved', 'mixed') or self._prospects_on_real_dates())

    # --- starting -----------------------------------------------------------------------------------------------------
    def check(self, steps=None, source='fresh'):
        """What run() would change, without saving. `steps`: a list of STEPS (None: the ticked ones). `source`: 'fresh'
        downloads today's data; 'file' reads the update file that is open (rosterupdate_use_file)."""
        return self._start('check', steps, None, source)

    def run(self, steps=None, target=None, source='fresh'):
        """All chosen steps, then one save. `target`: {'new': name} (name may be '') or {'slot': 'RosterCustom3'}; None
        makes a new roster, and is refused for a roster that was patched before."""
        return self._start('run', steps, target, source)

    def _start(self, kind, steps, target, source):
        c = self.ctl
        with c.lock:
            session = c.session
            if session is None:
                return self._refuse('Pick a roster in Settings first.')
            if c.busy or self._starting:
                return self._refuse(f'Wait for this to finish first: {c.busy or "a Patch run"}')
            if source not in ('fresh', 'file'):
                return self._refuse('There is no such source.')
            ticked = [s for s, on in self.ticks().items() if on] if steps is None else list(steps)
            if not ticked or any(s not in STEPS for s in ticked):
                return self._refuse('Tick at least one of Roster, Ratings, Ages and Prospects.')
            chosen = [s for s in STEPS if s in ticked]
            ru, pp = c.parts['rosterupdate'], c.parts['prospectupdate']
            if 'roster' in chosen and not any(on for k, on in ru.options().items() if k != 'ratings'):
                return self._refuse('Switch on at least one part of the Roster card.')
            if source == 'file' and not ru.file:
                return self._refuse('Open an update file first.')
            redo = 'ages' in chosen and 'prospects' not in chosen and self._had_prospects(session)
            if redo:
                chosen.append('prospects')
            where = None
            if kind == 'run':
                where = self._target(session, target)
                if 'error' in where:
                    return self._refuse(where['error'])
                try:
                    slots.refuse_while_playing()
                except core.SaveError as err:
                    return self._refuse(str(err))
            self._stop.clear()
            self.running = kind
            self.report = report = {
                'kind': kind, 'steps': [_step(s, chosen) for s in STEPS], 'failed': None, 'cancelled': False,
                'saved': None, 'warnings': [], 'state': None, 'when': time.time()}
            if redo:
                _warn(self._of(report, 'prospects'),
                      'Prospects were made in this roster before, so they are made again after the ages.')
            self._starting = True

        def work():
            now = []        # the steps at work
            try:
                self._work(kind, session, chosen, source, where, report, now)
            except Stopped:
                report['cancelled'] = True
            except Failed as err:
                self._fail(report, err.step, err.why)
            except core.SyncError as err:
                jobs.log_block(err)
                self._fail(report, now[0] if now else 'save', _words(err))
            except (core.CoreError, ValueError, OSError) as err:
                jobs.log_block(err)
                self._fail(report, now[0] if now else 'save', ' '.join(str(err).split('\n')))
            except Exception as err:  # noqa: BLE001 (the step that failed must still be named)
                self._fail(report, now[0] if now else 'save', jobs.log_unexpected(err))
            for s in report['steps']:
                if s['status'] in ('running', 'waiting'):
                    s['status'] = 'skipped'

        def done(_none):
            self.running = ''
            self._push()
            self._say(session, report)

        def failed(message):
            self.running = ''
            self._push()
            c.say(message, 'bad')
        name = session.name
        try:
            c.job(f'Checking {name}...' if kind == 'check' else f'Patching {name}...', work, done, failed)
        except BaseException:
            with c.lock:
                self.running = ''
                self._starting = False
            raise
        with c.lock:
            self._starting = False
        self._push()
        return None

    def cancel(self):
        if self.running:
            self._stop.set()

    def _target(self, session, target):
        """{slot, name, overwrite} for the save, or {error}. Under ctl.lock. `slot` None: the open roster's own."""
        build = self.ctl.builds.get(session.build_id)
        if build is None:
            return {'error': 'The build this roster belongs to is not there any more.'}
        if not target:
            if self.patched_before(session):
                return {'error': MUST_CHOOSE}
            target = {'new': ''}
        if not isinstance(target, dict) or not ('new' in target or 'slot' in target):
            return {'error': 'Choose where to save: a new roster or one you already have.'}
        if 'new' in target:
            slot = core.next_free_slot(build.save_dir)
            if slot is None:
                return {'error': 'Every roster slot is taken. Choose a roster to replace, or delete one in NHL 24.'}
            name = ' '.join(str(target['new'] or '').split())[:40] or f'Patched {datetime.date.today().isoformat()}'
            return {'slot': slot, 'name': name, 'overwrite': False}
        if target['slot'] == session.slot:
            return {'slot': None, 'name': None, 'overwrite': False}      # refused if the game saved it since
        found = next((x for x in core.list_slots(build.save_dir) if x['slot'] == target['slot']), None)
        if found is None:
            return {'error': 'That roster is not there any more.'}
        return {'slot': found['slot'], 'name': found['name'] or None, 'overwrite': True}      # backed up first

    # --- the work (in the job's thread) -------------------------------------------------------------------------------
    @staticmethod
    def _of(report, ident):
        return next(s for s in report['steps'] if s['id'] == ident)

    def _fail(self, report, step, why):
        report['failed'] = {'step': step, 'title': TITLES[step], 'why': why}
        for s in report['steps']:
            if s['id'] == step:
                s['status'] = 'failed'

    def _begin(self, report, now, idents):
        if self._stop.is_set():
            raise Stopped
        now[:] = idents
        for ident in idents:
            self._of(report, ident)['status'] = 'running'
        self._push()

    def _finish(self, report, now):
        for ident in now:
            s = self._of(report, ident)
            s.update(status='done', count=len(s['rows']), text=_plain(s))
        now[:] = []
        self._push()

    def _work(self, kind, session, chosen, source, where, report, now):
        c = self.ctl
        ru, pp, ages = c.parts['rosterupdate'], c.parts['prospectupdate'], c.parts['ages']
        with c.lock:
            trial = update_together.twin(session.roster)
            bases = ru._bases(session)
            skip, take = sorted(ru.skip), sorted(ru.take)
            before = {e['id'] for e in session.roster.edits()}
        pages, p_pages, update, data = {}, {}, None, [s for s in ('roster', 'ratings') if s in chosen]
        if data:
            update = self._roster_step(session, trial, data, source, bases, skip, take, pages, report, now)
            self._finish(report, now)
        if 'ages' in chosen:
            self._begin(report, now, ['ages'])
            with c.lock:
                self._ages_step(ages, trial, self._of(report, 'ages'))
            self._finish(report, now)
        if 'prospects' in chosen:
            self._begin(report, now, ['prospects'])
            self._prospects_step(pp, ages, trial, 'ages' in chosen, source, p_pages, self._of(report, 'prospects'))
            self._finish(report, now)
        if self._stop.is_set():
            raise Stopped
        blocking = trial.problems(odd=False)['blocking']
        if blocking:
            raise Failed('save', f"The game could not take the roster after this. {blocking[0]['message']}")
        if kind == 'check':
            self._keep_comparison(session, data, source, pages, update)
            with c.lock:
                report['state'] = self._state()
            return
        now[:] = []
        self._save(session, trial, before, chosen, source, where, skip, update, pages, p_pages, report)

    def _options(self, data):
        options = {k: v and 'roster' in data for k, v in self.ctl.parts['rosterupdate'].options().items()}
        options['ratings'] = 'ratings' in data
        return options

    def _preview(self, roster, options, source, bases, pages, progress=None):
        ru = self.ctl.parts['rosterupdate']
        extra = {}
        if source == 'file':
            extra = {'cache': ru.file['folder'], 'today': datetime.date.fromisoformat(ru.file['about']['date'])}
        return roster.preview_update(options, refresh=source == 'fresh', progress=progress, bases=bases, used=pages,
                                     **extra)

    def _roster_step(self, session, trial, data, source, bases, skip, take, pages, report, now):
        """The roster update and the ratings model: one comparison and one edit of the core, shown as two steps."""
        c, ru = self.ctl, self.ctl.parts['rosterupdate']
        self._begin(report, now, data)
        options = self._options(data)

        def progress(text, done, total):
            if self._stop.is_set():
                raise Stopped
            c.say(f'{text}...', 'info', .7 * done / total if total else -1)
        try:
            plan = self._preview(trial, options, source, bases, pages, progress)
            if ru.file and source == 'fresh' and ru._only_saved_nhl(plan['sources']):
                raise core.SyncError(PLAIN['saved'], 'saved')
            skipped = next((n for n in plan['notes'] if n.startswith(RATINGS_SKIPPED)), None)
            if skipped:
                raise Failed('ratings', skipped)
            exact = plan
            if skip or take:        # the rows as apply_update will make them
                run = trial._plan(World(bytearray(trial._db)), skip, take)
                exact = {**plan, 'changes': run.changes, 'conflicts': run.conflicts}
            if self._stop.is_set():
                raise Stopped
            c.say('Changing the roster...', 'info', .75)
            made = trial.apply_update(skip=skip, take=take)
        except (Stopped, Failed):
            raise
        except Exception as err:
            if len(data) == 2 and self._roster_alone_works(session, source, bases, skip, take):
                why = _words(err) if isinstance(err, core.SyncError) else ' '.join(str(err).split('\n'))
                jobs.log_block(err)
                self._of(report, 'roster')['status'] = 'done'
                raise Failed('ratings', why) from err
            raise
        rows = [x for x in exact['changes'] if x['key'] not in skip] + [x for x in exact['conflicts'] if x['key'] in take]
        mine = [x for x in exact['conflicts'] if x['key'] not in take]
        for ident in data:
            step = self._of(report, ident)
            here = (lambda x: x['switch'] == 'ratings') if ident == 'ratings' else (lambda x: x['switch'] != 'ratings')
            step['rows'] = [_row(x['name'], x['team'], x['text'], x['reason']) for x in rows if here(x)]
            step['conflicts'] = [{**_row(x['name'], x['team'], x['text'], x['reason']), 'key': x['key']}
                                 for x in mine if here(x)]
        first = self._of(report, data[0])
        for read in plan['sources']:
            if read['problem']:
                _warn(first, f"{read['name']}: {read['problem']}")
        named = plan.get('warnings') or []
        for note in plan['notes']:
            if note in made['failed'] or any(note.startswith(w['text'] + ':') for w in named):
                continue                                # said below, with the names apart
            rating = 'rating' in note.lower() or 'model scope' in note
            _warn(self._of(report, 'ratings' if rating and 'ratings' in data else data[0]), note)
        for w in named:
            _warn(first, w['text'], w['names'])
        if made['failed']:
            _warn(first, 'These changes could not be made; the rest were', made['failed'])
        if 'ratings' in data:
            unrated = [x['name'] for x in plan['ratings']
                       if x.get('status') in ('skipped', 'unmatched') and not x['reason'].startswith('set by hand')]
            if unrated:
                _warn(self._of(report, 'ratings'), 'These could not be rated and keep their rating', unrated)
        return {'plan': plan, 'made': made, 'options': options}

    def _roster_alone_works(self, session, source, bases, skip, take):
        """Whether the roster update without the ratings model goes through: then the ratings are what failed."""
        try:
            with self.ctl.lock:
                trial = update_together.twin(session.roster)
            self._preview(trial, self._options(['roster']), source, bases, {})
            trial.apply_update(skip=skip, take=take)
        except Exception:  # noqa: BLE001 (it fails without the ratings too: the roster step is named)
            return False
        return True

    def _ages_step(self, ages, trial, step):
        world = trial._world
        undated = [world.name(w) for w in world.named() if not players.known_birth(players.birth(world, w))]
        if undated:
            _warn(step, 'These have no birth date, so they keep the one they have', undated)
        cal = ages.calendar_of(world)
        if cal.state == 'unknown' and timeshift.detect(world, cal.refs or timeshift.default_references())['matched'] \
                < timeshift.MIN_REFERENCES:
            _warn(step, 'Too few players have a known birth date to tell which calendar this roster is on, so no birth '
                        'date was moved.')
            return
        plan, _made = ages.move_on(trial, timeshift.default_offset())
        for x in plan['changes']:
            step['rows'].append(_row(x['name'], CODES.get(x['club'], ''),
                                     f"born {x['birth_before']} -> {x['birth_after']}, age in game "
                                     f"{x['game_age_before']} -> {x['game_age_after']}"))
        if plan['blocked']:
            _warn(step, 'The save cannot hold the new date or draft year of these, so they keep theirs',
                  list(dict.fromkeys(x['name'] for x in plan['blocked'])))
        if plan['feb29']:
            _warn(step, 'Born on 29 February, moved to 28 February', plan['feb29'])
        if plan['duplicates']:
            _warn(step, 'Two players share this name and birth date afterwards',
                  [world.name(x['ids'][0]) for x in plan['duplicates']])

    def _csv(self, pp, scratch, step):
        """The player's CSV folder as the prospects step reads it: without the rows that cannot be read, and not at all
        when nothing in it can."""
        folder = pp.csv_folder()
        if not folder:
            return ''
        try:
            left = prospect_data.clean_csv_folder(folder, scratch, prospect_data.load_dataset())
        except (prospect_data.CsvImportError, OSError) as err:
            _warn(step, f"Your CSV folder was not used, so only the app's own list counts: {' '.join(str(err).split())}")
            return ''
        if left:
            _warn(step, 'These rows of your CSV folder could not be read and were left out', left)
        return scratch if left else folder

    def _prospects_step(self, pp, ages, trial, with_ages, source, pages, step):
        self.ctl.say('Checking the prospects...', 'info', .85)
        with tempfile.TemporaryDirectory(prefix='ot24-csv-') as scratch:
            res = pp.plan_for(trial._world, pages, cancel=self._stop, use_file=source == 'file',
                              folder=self._csv(pp, scratch, step))
        if res.get('cancelled') or self._stop.is_set():
            raise Stopped
        plan = res['plan']
        pp.edit_plan(trial, plan)
        failed = list(pp.last_result.get('failed') or ())
        wanted = [x for x in plan.get('changes') or () if x.get('action') in ('add', 'update')]
        refused = {str(f).split(':')[0] for f in failed}
        step['rows'] = [_row(x.get('name', ''), x.get('team', ''), x.get('text', ''), x.get('reason', ''))
                        for x in wanted if x.get('name') not in refused]
        # for the card and View changes: how many are new and updated, the draft classes, and "nothing left to add"
        new = sum(x.get('action') == 'add' and x.get('name') not in refused for x in wanted)
        counts = plan.get('counts') or {}
        step['summary'] = f"{new:,} new, {len(step['rows']) - new:,} updated" if step['rows'] else ''
        step['classes'] = plan.get('classes') or []
        step['all_in'] = bool(counts.get('same') and not any(counts.get(k) for k in ('add', 'update', 'skip')))
        step['counts'] = dict(counts)
        listed = {x.get('prospect_id') for x in plan.get('changes') or () if x.get('action') == 'skip'}
        step['skipped'] = [{'key': x.get('key') or f"skip:{x.get('prospect_id', '')}", 'name': x.get('name') or '(unknown)',
                            'reason': x.get('reason') or x.get('text') or ''}
                           for x in (plan.get('changes') or ()) if x.get('action') == 'skip']
        step['skipped'] += [{'key': f"skip:{x.get('prospect_id', '')}", 'name': x.get('name') or '(unknown)',
                             'reason': x.get('reason') or x.get('text') or ''}
                            for x in (plan.get('skipped') or ()) if x.get('prospect_id') not in listed]
        for note in (plan.get('live_problem'), *(plan.get('live_notes') or ())):
            if note:
                _warn(step, note)
        left, seen = {}, set()
        for x in plan.get('skipped') or ():
            why, who = str(x.get('reason') or ''), x.get('prospect_id') or x.get('name')
            if who not in seen and not any(word in why for word in EXPECTED_SKIPS):
                seen.add(who)
                left.setdefault(why, []).append(x.get('name') or str(who))
        for why, names in left.items():
            _warn(step, f'Left out: {why}', names)
        if plan.get('unplaced'):
            _warn(step, 'No club has room for these, so Franchise would not have them', plan['unplaced'])
        if failed:
            _warn(step, 'These could not be written; the others were', failed)
        if not with_ages:
            with self.ctl.lock:
                real = ages.calendar_of(trial._world).state == 'real'
            if real:
                _warn(step, f'Without Ages, everybody except these prospects is {timeshift.default_offset()} years '
                            'too young in a new Franchise.')

    def _keep_comparison(self, session, data, source, pages, update):
        """After a Check the roster update's own lists (clubs to untick, "changed by you") show the same comparison."""
        c, ru = self.ctl, self.ctl.parts['rosterupdate']
        if not data:
            return
        with c.lock:
            if source == 'fresh':
                ru.checked_date = datetime.date.today().isoformat()
                ru._clear_file()
                ru.pages = dict(pages)
            ru.together = None
            ru._compare(session, update['options'], update['plan']['sources'])
        ru._push()

    # --- the one save -------------------------------------------------------------------------------------------------
    def _save(self, session, trial, before, chosen, source, where, skip, update, pages, p_pages, report):
        c = self.ctl
        ru, pp = c.parts['rosterupdate'], c.parts['prospectupdate']
        new = [e['id'] for e in reversed(trial.edits()) if e['id'] not in before]
        with c.lock:
            if c.session is not session:
                raise Failed('save', 'Another roster was opened meanwhile, so nothing was saved.')
            if not new and where['slot'] is None and not session.dirty:
                self._record(session, chosen)
                return
            c.say('Saving the roster...', 'info', .97)
            build = c.builds.get(session.build_id)
            bases = dict(ru._all_bases().get(ru._place(session)) or {})
            old = session.roster
            session.roster = trial
            try:
                result = session.save(slot=where['slot'], name=where['name'], overwrite=where['overwrite'])
            except BaseException as err:
                session.roster = old
                if isinstance(err, core.SaveError):
                    raise Failed('save', str(err)) from err
                raise
            for ident in new:
                session.places[ident] = ('patch', None)
            report['saved'] = {'slot': result['slot'], 'label': result['label'], 'name': session.name,
                               'backup': result.get('backup')}
            report['state'] = self._state()
            place = ru._place(session)
            self.last = {'ids': new, 'place': place, 'bases': bases} if new else None
            self._undone = None
            if source == 'fresh':
                ru.checked_date = datetime.date.today().isoformat()
                ru._clear_file()
                ru.pages, pp.pages, pp.from_file = dict(pages), dict(p_pages), ''
            ru.plan = ru.together = pp.plan = pp.plan_state = None
            ru._settle_bases(session)       # a new slot takes the rating anchors of the one it came from
            made = update and update['made']
            if made and made['changed']:
                ru.applied = {'id': made['edit_id'], 'count': sum(made['done'].values()), 'failed': list(made['failed']),
                              'saved': False, 'before': None, 'had_ratings': bool(made['done'].get('ratings')),
                              'when': time.time()}
                if ru.applied['had_ratings']:
                    ru._keep_bases(session, update['plan'].get('ratings'), skip, prune=True, edit=made['edit_id'])
                    ru._settle_bases(session)
                ru._note_saved()
            self._record(session, chosen)
        c.remember(rosters={**(c.prefs.get('rosters') or {}), session.build_id: result['slot']})
        c.host.log(f"Patched and saved {result['slot']} of {build.name if build else session.build_id}."
                   + (f" The one before it is in the backups folder: {result['backup']}." if result.get('backup') else ''))
        c.edited('rosters')
        ru._push()
        pp._push()

    def _record(self, session, chosen):
        ru = self.ctl.parts['rosterupdate']
        done = dict(self._prefs().get('done') or {})
        place = ru._place(session)
        steps = set(chosen) | set((done.get(place) or {}).get('steps') or ())
        done[place] = {'when': time.time(), 'steps': [s for s in STEPS if s in steps]}
        self.ctl.remember(patchall={**self._prefs(), 'done': done})

    def _say(self, session, report):
        c = self.ctl
        if report['cancelled']:
            c.say('Cancelled. Nothing was changed.')
            return
        bad = report['failed']
        if bad:
            c.say(f"{bad['title']} failed, so nothing was saved. {bad['why']}", 'bad')
            return
        n = sum(s['count'] for s in report['steps'])
        many = f"{n:,} change{'' if n == 1 else 's'}"
        if report['kind'] == 'check':
            c.say(f'{session.name}: {many} to make. Nothing is changed yet.' if n else
                  f'{session.name}: nothing to change.', 'good')
        elif report['saved']:
            c.say(f"Patched and saved {report['saved']['name']}: {many}. In NHL 24 load it under Customize Rosters, "
                  'then start a new Franchise or Season with it.', 'good')
        else:
            c.say(f'{session.name}: nothing had to be changed.', 'good')

    # --- undo ---------------------------------------------------------------------------------------------------------
    def _state(self):
        s = self.ctl.session
        return id(s), tuple(e['id'] for e in s.roster.edits()) if s else ()

    def _can_undo(self):
        """The last run's edits are still the newest ones. Under ctl.lock."""
        s = self.ctl.session
        if not (s and self.last and s.can_undo):
            return False
        live = [e['id'] for e in reversed(s.roster.edits())]
        return live[-len(self.last['ids']):] == self.last['ids']

    def undo(self):
        """Take the whole run back in the open roster; Save writes it."""
        c = self.ctl
        with c.lock:
            if c.busy or not self._can_undo():
                return self._refuse('The patch is not the newest change of this roster.')
            for _ident in self.last['ids']:
                c.session.undo()
            self._undone, self.last, self.report = self.last, None, None
        c.say('The patch is taken back. Press Save to write it.', 'good')
        c.edited()
        self._push()
        return {'ok': True}

    def roster_saved(self):
        """The open roster was written: a run taken back before that is gone for good, with its rating anchors."""
        c, ru = self.ctl, self.ctl.parts['rosterupdate']
        with c.lock:
            s, mine = c.session, self._undone
            if not (s and mine) or set(mine['ids']) & {e['id'] for e in s.roster.edits()}:
                return
            self._undone = None
            all_bases = dict(ru._all_bases())
            all_bases.pop(mine['place'], None)
            if mine['bases']:
                all_bases[mine['place']] = mine['bases']
            ru._store_bases(all_bases)
            done = dict(self._prefs().get('done') or {})
            done.pop(mine['place'], None)
            c.remember(patchall={**self._prefs(), 'done': done})
        self._push()

    # --- the page -----------------------------------------------------------------------------------------------------
    def view(self):
        c = self.ctl
        with c.lock:
            s, r, ticks = c.session, self.report, self.ticks()
            out = {'busy': bool(c.busy), 'running': self.running, 'can_cancel': bool(self.running),
                   'steps': [], 'kind': '', 'failed': None, 'cancelled': False, 'saved': None, 'old': False,
                   'text': '', 'roster': s.name if s else '', 'patched_before': False, 'targets': [],
                   'can_new': False, 'unsaved': 0, 'can_undo': False,
                   'file': bool(c.parts['rosterupdate'].file)}
            steps = r['steps'] if r else [_step(x, [y for y, on in ticks.items() if on]) for x in STEPS]
            out['steps'] = [{**x, 'ticked': ticks[x['id']], 'warnings': list(x['warnings'])} for x in steps]
            out['warning_count'] = sum(len(x['warnings']) for x in out['steps'])
            if r:
                out.update(kind=r['kind'], failed=r['failed'], cancelled=r['cancelled'], saved=r['saved'],
                           old=bool(r['state'] and r['state'] != self._state()),
                           text='\n\n'.join(x['text'] for x in steps if x['text']))
            if s is None:
                return out
            build = c.builds.get(s.build_id)
            if build is not None:
                out['targets'] = [{'slot': x['slot'], 'label': x['label'], 'name': title(x['name'], x['label']),
                                   'saved': friendly_date(x['modified']), 'open': x['slot'] == s.slot}
                                  for x in core.list_slots(build.save_dir)]
                out['can_new'] = core.next_free_slot(build.save_dir) is not None
            if not self.running:
                out.update(patched_before=self.patched_before(s), can_undo=self._can_undo() and not c.busy,
                           unsaved=len(s.pending()))
            return out


def _words(err):
    """A download's error in the roster update's plain words."""
    return PLAIN.get(err.code, str(err))
