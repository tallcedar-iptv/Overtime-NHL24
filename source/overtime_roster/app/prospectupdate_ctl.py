"""Patch tab's optional Prospects update card.

Off by default. Check previews the bundled credited draft-class seed against the open roster (it asks NHL.com who holds the drafted
players' rights; no writes);
Apply creates/updates the default-pool prospects in the open roster as one edit for Save/Undo; nothing is saved here.
The dataset/model and headless game-apply engine live in nhl24_core (prospect_data.py, prospect_model.py,
prospect_update.py); this part only exposes them in Patch. The draft-board options (off by default) reorder each class's
own ratings by public rankings (prospect_board.py), and the rights option (on by default) keeps drafted, unsigned
players with their NHL club; they only change what the next Check plans.
"""
import os
import threading

import nhl24_core as core
from nhl24_core import prospect_board, prospect_data, prospect_rights, prospect_update, timeshift
from nhl24_core.errors import Cancelled as CoreCancelled

from . import update_file
from .registry import Part
from .shell import friendly_date


def _class_counts(plan, folder):
    """One row per draft class in the plan: its real year, the year the game gets, and how many prospects are new,
    updated, unchanged or skipped. Players kept with their NHL club are in no class."""
    actions = {x.get('prospect_id'): x.get('action') for x in plan.get('skipped') or [] if x.get('prospect_id')}
    actions = {key: 'skip' for key in actions}
    actions.update({x.get('prospect_id'): x.get('action') for x in plan.get('changes') or []})
    if not actions:
        return []
    target = int(plan.get('target_year') or 2027)
    shift = int(plan.get('game_target_year') or prospect_update.GAME_TARGET_DRAFT_YEAR) - target
    # a change row carries the prospect as planned: his club may have no place for him (back in the draft), and the
    # drafted players added from NHL.com are in no dataset
    planned = {x.get('prospect_id'): x['prospect'] for x in plan.get('changes') or [] if x.get('prospect')}
    pool = prospect_update.load_dataset_with_csv(csv_folder=folder or None).get('prospects', [])
    ids = {p.get('prospect_id') for p in pool}
    out = {}
    for p in [*pool, *(p for key, p in planned.items() if key not in ids)]:
        action = actions.get(p.get('prospect_id'))
        p = planned.get(p.get('prospect_id')) or p
        if not action or prospect_update._keeps_club(p, plan.get('rights')):
            continue
        year = prospect_update._draft_class_year(p, {'target_year': target})
        row = out.setdefault(year, {'year': year, 'game_year': year + shift, 'add': 0, 'update': 0, 'same': 0,
                                    'skip': 0})
        row[action] += 1
    return [out[year] for year in sorted(out)]


class ProspectUpdateCtl(Part):
    SLICES = {'prospectupdate': 'view'}
    CALLS = {'prospectupdate_toggle': 'set_enabled', 'prospectupdate_check': 'check',
             'prospectupdate_apply': 'apply', 'prospectupdate_undo': 'undo',
             'prospectupdate_csv': 'set_csv_folder', 'prospectupdate_templates': 'save_templates',
             'prospectupdate_board': 'set_board',
             'prospectupdate_save_file': 'save_file', 'prospectupdate_use_file': 'use_file',
             'prospectupdate_cancel': 'cancel'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.plan = None
        self.plan_state = None
        self.problem = ''
        self.running = ''
        self.applied = None
        self.pages = {}                 # page records its last Check used
        self.from_file = ''             # date of the update file its last Check read, or ''
        self._stop_never = object()
        self._stop = threading.Event()
        self.last_result = None

    def _prefs(self):
        return self.ctl.prefs.get('prospectupdate') or {}

    def enabled(self):
        return bool(self._prefs().get('enabled', False))

    def _remember(self, **kv):
        self.ctl.remember(prospectupdate={**self._prefs(), **kv})

    def _push(self):
        self.ctl.changed('prospectupdate', 'patch')

    def _clear_together(self):
        """A prospects choice changed: a combined plan made with the old choice cannot stand."""
        ru = self.ctl.parts.get('rosterupdate')
        if ru is not None and getattr(ru, 'together', None):
            ru.together = None
            ru._push()

    def roster_changed(self):
        self.plan = None
        self.plan_state = None
        self.problem = ''
        self.applied = None
        self.from_file = ''
        self._clear_together()
        self._push()

    def build_changed(self):
        self._push()

    def _state(self):
        s = self.ctl.session
        return id(s), tuple(e['id'] for e in s.roster.edits()) if s else None

    def set_enabled(self, on):
        if self.ctl.busy:
            return self._refuse(f'Wait for this to finish first: {self.ctl.busy}')
        self._remember(enabled=bool(on))
        if not on:
            self.plan = None
            self.problem = ''
        self._clear_together()
        self._push()
        return None

    def board(self):
        """The options the player picked: {'order': bool, 'certainty': bool, 'rights': bool}. The first two are off by
        default; 'rights' is on (checked in a Franchise on 26 December 2026)."""
        prefs = self._prefs()
        return {name: bool(prefs.get(f'board_{name}', name == 'rights')) for name in ('order', 'certainty', 'rights')}

    def board_option(self):
        """`prospect_update.load_plan`'s `board` for the options picked, or None when the order is off (then the plan is
        made exactly as without these options)."""
        b = self.board()
        if not b['order']:
            return None
        return {'certainty': prospect_board.CERTAINTY if b['certainty'] else 0}

    def set_board(self, name, on):
        """Order real prospects by public rankings ('order'), and make the strongest first-rounders one likelihood step
        surer ('certainty', only used with the order); keep drafted, unsigned players with their NHL club ('rights'). The
        next Check uses them; nothing is changed until Apply."""
        if self.ctl.busy:
            return self._refuse(f'Wait for this to finish first: {self.ctl.busy}')
        if name not in ('order', 'certainty', 'rights'):
            return self._refuse('There is no such option.')
        self._remember(**{f'board_{name}': bool(on)})
        self.plan = None
        self.plan_state = None
        self.problem = ''
        self._clear_together()
        self._push()
        return None

    def csv_folder(self):
        return str(self._prefs().get('csv_folder') or '')

    def set_csv_folder(self, path=''):
        """Use your own hand-filled prospects CSV folder on top of the bundled seed ('' stops using it)."""
        if self.ctl.busy:
            return self._refuse(f'Wait for this to finish first: {self.ctl.busy}')
        path = os.path.normpath(str(path or '').strip().strip('"')) if str(path or '').strip() else ''
        if path and not os.path.isfile(os.path.join(path, 'prospects.csv')) \
                and not os.path.isfile(os.path.join(path, 'season_stats.csv')):
            return self._refuse('That folder has no prospects.csv or season_stats.csv in it.')
        self._remember(csv_folder=path)
        self.plan = None
        self.plan_state = None
        self.problem = ''
        self._clear_together()
        self._push()
        return None

    def save_templates(self, folder=''):
        """Put the four CSV templates into a folder the player picked; a file that is already there is never replaced."""
        folder = os.path.normpath(str(folder or '').strip().strip('"')) if str(folder or '').strip() else ''
        if not folder or not os.path.isdir(folder):
            return self._refuse('That folder is not there.')
        try:
            prospect_data.save_csv_templates(folder)
        except FileExistsError as err:
            return self._refuse(f'{os.path.basename(str(err))} is already in that folder. Pick an empty folder.')
        except OSError as err:
            return self._refuse(f'The templates could not be saved there: {err.strerror or err}')
        self.ctl.say(f'The CSV templates are in {folder}. Put your own rows in place of the example ones, then press '
                     'Add a CSV folder.', 'good')
        return None

    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        return {'error': why}

    def _session(self):
        session = self.ctl.session
        if session is None:
            return None
        return session

    def _active_file(self):
        ru = self.ctl.parts.get('rosterupdate')
        return getattr(ru, 'file', None) if ru is not None else None

    def save_file(self, folder=''):
        return self.ctl.parts['rosterupdate'].save_file(folder)

    def use_file(self, path=''):
        return self.ctl.parts['rosterupdate'].use_file(path)

    def plan_for(self, world, pages=None, cancel=None, use_file=True, folder=None):
        """The prospects plan for a roster world, fetching the rights page when there is no file (called in a job, not
        under ctl.lock while the web is read). Returns {cancelled} or {plan, pages, from_file}."""
        pages = pages if pages is not None else {}
        cancel_set = cancel.is_set if cancel is not None else (lambda: False)
        folder = self.csv_folder() if folder is None else folder
        board, rights = self.board_option(), self.board()['rights']
        active = self._active_file() if use_file else None
        has_file = bool(active and 'prospects' in active.get('parts', []))
        file_gap = bool(active and not has_file)
        file_date = active['about']['date'] if has_file else ''
        live, lost = None, ''
        if cancel_set():
            return {'cancelled': True}
        if file_gap:
            lost = "The file has no prospects' rights part, so the bundled prospects list is used."
        else:
            try:
                if has_file:
                    live = prospect_rights.gather(prospect_rights.target_year(), refresh=False,
                                                  cache=active['folder'], used=pages, cancelled=cancel_set)
                else:
                    live = prospect_rights.gather(prospect_rights.target_year(), used=pages, cancelled=cancel_set)
            except CoreCancelled:
                return {'cancelled': True}
            except core.SyncError as e:         # the bundled list alone still works
                lost = str(e)
        if cancel_set():
            return {'cancelled': True}
        # a time-shifted roster (tools/timeshift.py) is matched on its shifted birth dates
        plan = timeshift.app_prospects_preview(world, csv_folder=folder or None,
                                               **({'board': board} if board else {}),
                                               **({'rights': True} if rights else {}),
                                               **({'live': live} if live else {}))
        plan['live'] = bool(live)
        plan['live_problem'] = lost and (f'{lost} Drafted players are with the club that drafted them, even if they '
                                         'were traded since. Check again later.')
        plan['live_notes'] = list((live or {}).get('notes') or [])
        for row in prospect_data.template_example_rows(folder) if folder else []:
            where, name = row.split(' (', 1)
            plan['skipped'] = list(plan.get('skipped') or []) + [{
                'prospect_id': where, 'name': name.rstrip(')'),
                'reason': f"{where} is still the template's example row, so it was left out."}]
        plan['classes'] = _class_counts(plan, folder)
        return {'plan': plan, 'pages': dict(pages), 'from_file': file_date}

    def check(self):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        session = self._session()
        if session is None:
            return self._refuse('Pick a roster in Settings first.')
        if not self.enabled():
            return self._refuse('Switch on the prospects update first.')
        folder = self.csv_folder()
        board, rights = self.board_option(), self.board()['rights']
        if folder and not os.path.isdir(folder):
            return self._refuse(f'Your prospects CSV folder is not there any more: {folder}')
        self.running = 'check'
        self.problem = ''
        pages = {}

        def work():
            return self.plan_for(session.roster._world, pages, cancel=self._stop)

        def done(result):
            self.running = ''
            if result.get('cancelled'):
                c.say('Cancelled. Nothing was changed.')
                self._push()
                return
            plan = result['plan']
            self.plan = plan
            self.plan_state = self._state()
            self.applied = None
            self.pages = dict(result.get('pages') or {})
            self.from_file = result.get('from_file') or ''
            counts = plan.get('counts') or {}
            self._push()
            if counts.get('add') or counts.get('update'):
                c.say(f"Prospects: {counts.get('add', 0)} new, {counts.get('update', 0)} to update, "
                      f"{counts.get('skip', 0)} skipped.", 'good')
            else:
                c.say(f"Prospects: nothing to change ({counts.get('same', 0)} already up to date).", 'info')

        def failed(message):
            self.running = ''
            self.problem = str(message)
            self.plan = None
            self._push()
            lines = str(message).split('\n')
            c.say(f'{lines[0]} {lines[1]} The card lists the rest.' if len(lines) > 2 else ' '.join(lines), 'bad')

        self._stop.clear()
        try:
            c.job('Checking the prospects...', work, done, failed, expected=(core.CoreError, ValueError))
        except BaseException:
            self.running = ''
            raise
        return None

    def cancel(self):
        if self.running == 'check':
            self._stop.set()
        return None

    def _ready(self):
        return bool(self.plan and self.plan_state == self._state())

    def _chosen_count(self):
        if not self.plan:
            return 0
        return sum(c.get('action') in ('add', 'update') for c in self.plan.get('changes') or [])

    def edit_plan(self, roster, plan):
        """One roster Edit that applies `plan` through nhl24_core's prospects engine."""
        def make(r):
            def inner(world):
                res = prospect_update.apply(world, plan)
                self.last_result = res
                lines = [f"{c['name']}: {c['text']}" for c in plan.get('changes') or []
                         if c.get('action') in ('add', 'update')]
                lines += [f'Could not make: {x}' for x in res.get('failed') or []]
                msg = (f"Prospects update: {len(res['added'])} new, {len(res['updated'])} updated"
                       + (f", {len(res['failed'])} failed." if res.get('failed') else '.'))
                return msg, lines, res.get('ids') or []
            return r._edit('prospects', inner)
        return make(roster)

    def applied_count(self, plan):
        """How many prospects in `plan` are to be added or updated."""
        return sum(c.get('action') in ('add', 'update') for c in plan.get('changes') or [])

    def apply(self):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        session = self._session()
        if session is None:
            return self._refuse('Pick a roster in Settings first.')
        if not self._ready() or not self._chosen_count():
            return self._refuse('Press Check first; there is nothing ready to apply.')

        def work():
            with c.lock:
                made = c.edit(lambda r: self.edit_plan(r, self.plan), tab='patch', in_job=True)
                if 'error' in made:
                    raise core.EditError(made['error'])
                if made.get('changed'):
                    self.applied = {'id': made.get('edit_id'), 'count': self._chosen_count()}
                else:
                    self.applied = None
                return made

        def done(made):
            self.running = ''
            if not made.get('changed'):
                c.say('Nothing had to be changed.')
                self.plan = None
                self._push()
                return
            with c.lock:
                self.plan = None
                self.plan_state = None
            c.say(f"{session.name}: {made['message']} Press Save to keep it, or Undo to take it back.", 'good')
            self._push()

        def failed(message):
            self.running = ''
            self.problem = str(message)
            self._push()
            c.say(message, 'bad')

        self.running = 'apply'
        try:
            c.job('Applying the prospects...', work, done, failed, expected=(core.CoreError, ValueError))
        except BaseException:
            self.running = ''
            raise
        return None

    def _can_undo(self):
        s, mine = self.ctl.session, self.applied
        if not (s and mine and s.can_undo):
            return False
        live = [e['id'] for e in s.pending() if not e['undone']]
        return bool(live) and live[-1] == mine['id']

    def undo(self):
        c = self.ctl
        with c.lock:
            if c.busy or not self._can_undo():
                return self._refuse('The prospects update is not the newest edit, or it is already saved.')
            reply = c.parts['save'].undo()
        if reply.get('error'):
            return reply
        self.applied = None
        self.plan = None
        self.plan_state = None
        self._push()
        return reply

    def view(self):
        c = self.ctl
        with c.lock:
            session = c.session
            enabled = self.enabled()
            plan = self.plan if self._ready() else None
            problem = self.problem
            applied = self.applied if self._can_undo() else None
            busy = bool(getattr(c, 'busy', None))
            running = self.running
            roster_name = session.name if session else ''
            roster_open = session is not None
        changes = []
        skipped = []
        counts = {'add': 0, 'update': 0, 'same': 0, 'skip': 0}
        meta = {}
        if plan:
            counts = plan.get('counts') or counts
            for item in plan.get('changes') or []:
                row = {k: item.get(k) for k in ('key', 'action', 'name', 'position', 'team', 'text', 'reason')}
                if item.get('action') in ('add', 'update'):
                    changes.append(row)
                elif item.get('action') == 'skip':
                    skipped.append(row)
            listed = {x.get('prospect_id') for x in plan.get('changes') or [] if x.get('action') == 'skip'}
            for item in plan.get('skipped') or []:
                if item.get('prospect_id') in listed:       # the plan repeats its skipped changes here
                    continue
                skipped.append({'key': f"skip:{item.get('prospect_id', '')}", 'action': 'skip',
                                'name': item.get('name', ''), 'position': '', 'team': '',
                                'text': item.get('reason', ''), 'reason': item.get('reason', '')})
            meta = {'dataset_id': plan.get('dataset_id', ''), 'as_of': plan.get('as_of', ''),
                    'source': plan.get('source', ''), 'target_year': plan.get('target_year', 2027),
                    'draft_classes': plan.get('draft_classes', []), 'board': plan.get('board'),
                    'rights': plan.get('rights'), 'live': bool(plan.get('live')),
                    'warnings': [x for x in (plan.get('live_problem'), *(plan.get('live_notes') or ())) if x]}
        return {'enabled': enabled, 'roster': roster_name if roster_open else '', 'roster_open': roster_open,
                'csv_folder': self.csv_folder(), 'board': self.board(),
                'file': {'date': self.from_file, 'when': update_file.date_text(self.from_file)} if self.from_file else None,
                'busy': busy, 'running': running, 'problem': problem, 'checked': plan is not None,
                'all_in': bool(plan and counts.get('same', 0) > 0 and not any(counts.get(k, 0) for k in ('add', 'update', 'skip'))),
                'counts': counts, 'changes': changes, 'skipped': skipped,
                'classes': (plan or {}).get('classes') or [],
                'can': {'check': bool(enabled and roster_open and not busy),
                        'apply': bool(enabled and plan and self._chosen_count() and not busy),
                        'undo': bool(applied and not busy),
                        'cancel': bool(running == 'check' and busy)},
                'meta': meta}
