"""The Patch tab's Franchise ages card, and the open roster's calendar.

NHL 24's Franchise starts in 2023-24, so a roster with real birth dates makes everybody too young there. The card moves
the birth dates back (nhl24_core.timeshift), as one step for Undo, and only when the player asks. Nothing is saved here.

A roster moved like that still shows real ages and takes real birth dates everywhere in the app: the Roster tab, the
player card, the New player window and the spreadsheet ask `calendar()` and convert. It is measured once for each state
of the open roster (another edit, Undo, Redo or another roster measures it again).

    Check    a dry run. Nothing changes.
    Apply    moves the birth dates in the open roster, after a question.
    Back     puts real birth dates back, after a question.
"""
import collections

import nhl24_core as core
from nhl24_core import players, timeshift

from .registry import Part

SAMPLES = ('McDavid', 'Bedard', 'Celebrini', 'Crosby', 'Matthews', 'MacKinnon', 'Makar', 'Ovechkin')
SHOWN = 8       # names in one warning


class Calendar:
    """How far the open roster's birth dates are moved. `state`: 'real', 'moved', 'mixed' (the matched players disagree),
    'conflict' (most of them disagree with the well-known NHL players) or 'unknown'."""

    def __init__(self, state='real', offset=0, rows=None):
        self.state, self.offset, self.rows = state, offset, rows or {}

    def years(self, w=None):
        """Years to add to the stored birth date of player `w` (None: a player not made yet) for the real one."""
        own = self.rows.get(w)
        if self.state in ('mixed', 'conflict'):
            return self.offset if own is None else own
        if not self.offset or own == 0:         # own 0: a real date written after the roster was moved
            return 0
        return self.offset

    def real(self, w, stored):
        years = self.years(w)
        return timeshift.shift_date(stored, years) if years else stored

    def stored(self, w, real):
        years = self.years(w)
        return timeshift.shift_date(real, -years) if years else real

    def span(self, w=None):
        """(first, last) real birth date the save can hold."""
        return self.real(w, players.BIRTH[0]), self.real(w, players.BIRTH[1])


def measure(world):
    """The Calendar of a roster."""
    if not hasattr(world, 'named'):             # a stand-in without players' dates (tests)
        return Calendar()
    found = timeshift.detect(world, timeshift.default_references())
    if found['matched'] < timeshift.MIN_REFERENCES:
        return Calendar('unknown')
    # the well-known NHL players say what the roster itself is on, whatever was added to it later
    base = _nhl_offset(world, found['rows'])
    offset = found['offset']
    if offset is not None and base in (None, offset):
        return Calendar('moved' if offset else 'real', offset, found['rows'])
    if base is None:
        return Calendar('unknown')
    # A majority on another calendar (many prospects added later) would make the engine take everybody else to be on it
    # too and move them a second time, so that case is only shown, never moved.
    return Calendar('mixed' if offset is None else 'conflict', base, found['rows'])


def _nhl_offset(world, rows):
    """The offset most of the well-known NHL players among `rows` are on, or None."""
    known = {(first, last) for first, last, _born in timeshift.ANCHORS}
    votes = collections.Counter(k for w, k in rows.items() if (world.first(w), world.last(w)) in known)
    total = sum(votes.values())
    if total < timeshift.MIN_REFERENCES:
        return None
    offset, n = votes.most_common(1)[0]
    return offset if n / total >= timeshift.AGREEMENT else None


def reword(roster, made, message, changes):
    """Give the newest edit of `roster`, which `made` it, other words (My edits, the Help bar, the log)."""
    if not made.get('changed'):
        return made
    step = roster._steps[-1]
    step.message, step.changes = message, changes
    return {**made, 'message': message, 'changes': changes}


def _names(rows):
    more = f' and {len(rows) - SHOWN} more' if len(rows) > SHOWN else ''
    return ', '.join(rows[:SHOWN]) + more


def _count(n, word='player'):
    return f'{n:,} {word}' if n == 1 else f'{n:,} {word}s'


class AgesCtl(Part):
    SLICES = {'ages': 'view'}
    CALLS = {'ages_check': 'check', 'ages_apply': 'apply', 'ages_back': 'back'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self._measured = (None, None, None)     # (session, newest edit id, Calendar)
        self.report = None                      # what Check found, with the state it was found in

    def roster_changed(self):
        self._measured = (None, None, None)
        self.report = None

    # --- the calendar (under ctl.lock) ---------------------------------------------------------------------------------
    def _version(self):
        edits = self.ctl.session.roster.edits()
        return edits[0]['id'] if edits else 0

    def calendar(self):
        s = self.ctl.session
        if s is None:
            return Calendar()
        version = self._version()
        if self._measured[0] is not s or self._measured[1] != version:
            self._measured = (s, version, measure(getattr(s.roster, '_world', None)))
        return self._measured[2]

    def births(self):
        """born(player id) -> his real birth date, for reading many players of the open roster at once."""
        cal, world = self.calendar(), self.ctl.session.roster._world
        return lambda w: cal.real(w, players.birth(world, w))

    def player(self, p):
        """A Player of the core with the real age and birth date."""
        cal = self.calendar()
        if not cal.years(p['id']):
            return p
        low, high = cal.span(p['id'])
        fields, born = [], None
        for f in p['fields']:
            if f['key'] == 'birth':
                born = cal.real(p['id'], f['value'])
                f = {**f, 'value': born, 'low': low, 'high': high}
            fields.append(f)
        return {**p, 'fields': fields, 'age': players.age(born), 'birth_year': int(born[:4])}

    # --- what the card does --------------------------------------------------------------------------------------------
    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        return {'error': why}

    def _ready(self):
        """The open roster, or the reason nothing can be done."""
        c = self.ctl
        if c.busy:
            return None, f'Wait for this to finish first: {c.busy}'
        if c.session is None:
            return None, 'Pick a roster in Setup first.'
        return c.session, ''

    def _target(self):
        return timeshift.default_offset()

    def _plan(self, target):
        """The engine's plan to `target` years back. Under ctl.lock."""
        cal = self.calendar()
        if cal.state in ('unknown', 'conflict'):
            raise core.EditError('The app cannot tell which calendar this roster is on, so nothing is moved.')
        return timeshift.plan(self.ctl.session.roster._world, target, refs=timeshift.default_references(),
                              assume_current=cal.offset)

    def check(self):
        c = self.ctl
        session, why = self._ready()
        if why:
            return self._refuse(why)

        def work():
            with c.lock:
                if c.session is not session:
                    return None
                target = self._target()
                return {**self._report(self._plan(target), target), 'state': (session, self._version())}

        def done(report):
            self.report = report
            if report:
                c.say(f"Franchise ages: {_count(report['move'])} would move. Nothing is changed yet." if report['move']
                      else 'Franchise ages: nothing to move.', 'info')
            c.changed('ages')
        c.job('Checking the ages...', work, done, expected=(core.CoreError, ValueError))
        return None

    def _report(self, plan, target):
        """What the card shows of a plan. Under ctl.lock."""
        world = self.ctl.session.roster._world
        cal = self.calendar()
        after = {x['id']: x['game_age_after'] for x in plan['changes']}
        young_now = young_after = 0
        for w in world.named():
            try:
                age = timeshift.age_on(players.birth(world, w), timeshift.GAME_DATE)
            except (ValueError, KeyError):
                continue
            young_now += age < 18
            young_after += after.get(w, age) < 18
        by_name = {x['name']: x for x in plan['changes']}
        known = {last: f'{first} {last}' for first, last, _born in timeshift.ANCHORS}
        picked = [by_name[known[last]] for last in SAMPLES if known.get(last) in by_name][:5]
        picked += [x for x in plan['changes'] if x not in picked][:5 - len(picked)]
        samples = [{'id': x['id'], 'name': x['name'], 'before': x['game_age_before'], 'after': x['game_age_after'],
                    'real': players.age(cal.real(x['id'], x['birth_before']))} for x in picked]
        warnings = []
        if plan['blocked']:
            who = [f"{x['name']} (born {x['before']})" for x in plan['blocked']]
            warnings.append(f"Cannot be applied: the save cannot hold the new date or draft year of "
                            f"{_count(len(who))}: {_names(who)}.")
        if cal.state == 'mixed':
            warnings.append('Some players in this roster are on real dates and some are moved. Apply puts everybody on '
                            'one calendar.')
        if plan['duplicates']:
            twins = [world.name(x['ids'][0]) for x in plan['duplicates']]
            warnings.append(f"{_count(len(twins), 'name')} would be held by two players with the same birth date "
                            f"afterwards: {_names(twins)}.")
        if plan['feb29']:
            warnings.append(f"{_count(len(plan['feb29']))} born on 29 February move to 28 February: "
                            f"{_names(plan['feb29'])}.")
        return {'target': target, 'move': len(plan['changes']), 'blocked': len(plan['blocked']), 'samples': samples,
                'young_now': young_now, 'young_after': young_after, 'warnings': warnings}

    def _fresh_report(self):
        r = self.report
        s = self.ctl.session
        if not r or s is None or r['state'][0] is not s or r['state'][1] != self._version():
            return None
        return r

    def apply(self):
        c = self.ctl
        with c.lock:
            session, why = self._ready()
            report = None if why else self._fresh_report()
        if why:
            return self._refuse(why)
        if not report or not report['move']:
            return self._refuse('Press Check first; there is nothing ready to apply.')
        if report['blocked']:
            return self._refuse(report['warnings'][0])
        target = report['target']
        c.shell.ask('Move the birth dates for Franchise?', [
            f"{_count(report['move'])} in the open roster get a birth date on the calendar {target} years back. "
            'Draft years move with them.',
            'It is one step: Undo takes it back. Nothing is written until you press Save.',
            'Then start a new Franchise. Franchise saves you already have keep their dates.'],
            [('Move the birth dates', 'go', 'primary'), ('Cancel', 'no', 'plain')],
            {'go': lambda: self._move(session, report['state'][1], target)})
        return None

    def back(self):
        c = self.ctl
        with c.lock:
            session, why = self._ready()
            if not why and self.calendar().state not in ('moved', 'mixed'):
                why = 'This roster has real birth dates already.'
            version = None if why else self._version()
        if why:
            return self._refuse(why)
        c.shell.ask('Go back to real birth dates?', [
            "Every player in the open roster gets the real birth date and draft year again. In NHL 24's Franchise they "
            'are then younger than in real life.',
            'It is one step: Undo takes it back. Nothing is written until you press Save.'],
            [('Use real birth dates', 'go', 'primary'), ('Cancel', 'no', 'plain')],
            {'go': lambda: self._move(session, version, 0)})
        return None

    def _move(self, session, version, target):
        """Run the move as a job, on the roster state the question was asked about."""
        c = self.ctl

        def work():
            with c.lock:
                if c.session is not session or self._version() != version:
                    raise core.EditError('The roster changed since the question. Press Check again.')
                plan = self._plan(target)
                if plan['blocked']:
                    raise core.EditError(self._report(plan, target)['warnings'][0])
                base = self.calendar().offset

                def run(roster):
                    made = timeshift.apply_to_roster(roster, target, prospects=False, refs=timeshift.default_references(),
                                                     assume_current=base)
                    n = _count(made['shift']['count'])
                    text = (f'Franchise ages: birth dates of {n} moved to the calendar {target} years back.' if target
                            else f'Real birth dates again for {n}.')
                    return reword(roster, made, text, [])
                return c.edit(run, tab='patch', in_job=True)

        def done(made):
            self.report = None
            if 'error' not in made:
                c.say(f"{made['message']} Press Save to keep it, then start a new Franchise." if made['changed']
                      else 'Nothing had to be moved.', 'good')
            c.changed('ages')
        c.job('Moving the birth dates...', work, done, expected=(core.CoreError, ValueError))

    # --- the card ------------------------------------------------------------------------------------------------------
    def view(self):
        c = self.ctl
        with c.lock:
            s = c.session
            busy = bool(c.busy)
            if s is None:
                return {'open': False, 'busy': busy}
            cal, target = self.calendar(), self._target()
            report = self._fresh_report()
            report = {k: v for k, v in report.items() if k != 'state'} if report else None
            tone = 'caution'
            if cal.state == 'unknown':
                text = ('The app cannot tell which calendar this roster is on: it finds too few well-known players, or '
                        'they disagree. Nothing is moved, and ages are shown as the roster stores them.')
            elif cal.state == 'conflict':
                text = ('Most players added later are on another calendar than the NHL players. Moving now would move '
                        'some players twice, so nothing is moved. Take those additions back (Undo, or a backup).')
            elif cal.state == 'mixed':
                text = 'Mixed: some players have real birth dates and some are moved. Check, then Apply.'
            elif cal.state == 'real':
                text = (f"Real birth dates. A new Franchise starts in 2023, so players there are {target} years younger "
                        'than today.')
            elif cal.offset == target:
                tone = 'good'
                text = (f'Franchise calendar: birth dates are moved {target} years back, so ages in a new Franchise are '
                        'meant to match real ages. This app still shows real ages and birth dates.')
            else:
                text = (f'Birth dates are moved {cal.offset} years back, but this season needs {target}. Check, then '
                        'Apply.')
            return {'open': True, 'busy': busy, 'roster': s.name, 'calendar': cal.state, 'text': text, 'tone': tone,
                    'report': report,
                    'can': {'check': not busy and cal.state not in ('unknown', 'conflict'),
                            'apply': bool(report and report['move'] and not report['blocked'] and not busy),
                            'back': cal.state in ('moved', 'mixed') and not busy}}
