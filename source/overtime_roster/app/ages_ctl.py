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
import nhl24_core as core
from nhl24_core import players, prospect_rights, prospect_update, timeshift

from .registry import Part

SAMPLES = ('McDavid', 'Bedard', 'Celebrini', 'Crosby', 'Matthews', 'MacKinnon', 'Makar', 'Ovechkin')
SHOWN = 3       # names in one warning


class Calendar:
    """How far the open roster's birth dates are moved. `offset` is the roster's own (from the well-known NHL players),
    `others` {player id: years} the players who are not on it. `state`: 'real', 'moved', 'mixed' (moved, with players
    added since who still have real dates) or 'unknown'."""

    def __init__(self, state='real', offset=0, others=None, refs=None, still=(), placed=()):
        self.state, self.offset, self.others, self.refs = state, offset, others or {}, refs
        self.still = frozenset(still)       # historical players: never moved, so their stored date is the real one
        self.placed = frozenset(placed)     # made younger for their draft class: in `others`, and never moved either

    def stragglers(self):
        """How many players added after the move still have real birth dates."""
        return sum(1 for w, years in self.others.items() if years == 0 and w not in self.placed)

    def years(self, w=None):
        """Years to add to the stored birth date of player `w` (None: a player not made yet) for the real one."""
        return self.others.get(w, 0 if w in self.still else self.offset)

    @property
    def converts(self):
        """Whether any player's stored birth date is not the real one."""
        return bool(self.offset or self.others)

    def real(self, w, stored):
        years = self.years(w)
        return timeshift.shift_date(stored, years) if years else stored

    def stored(self, w, real):
        years = self.years(w)
        return timeshift.shift_date(real, -years) if years else real

    def span(self, w=None):
        """(first, last) real birth date the save can hold."""
        return self.real(w, players.BIRTH[0]), self.real(w, players.BIRTH[1])


def measure(world, refs=None):
    """The Calendar of a roster."""
    if not hasattr(world, 'named'):             # a stand-in without players' dates (tests)
        return Calendar()
    refs = timeshift.default_references() if refs is None else refs
    found = timeshift.detect(world, refs)
    offset = found['offset']
    if offset is None:
        return Calendar('unknown', refs=refs)
    moved = timeshift.default_offset()
    others, placed = {}, set()
    for w, years in found['rows'].items():
        if years != offset and timeshift.settled(world, w, found):
            others[w] = years
            placed.add(w)
            continue
        if years == offset or w in found['anchor_rows']:       # a well-known player is on the roster's calendar always
            continue
        # A real date, or (a prospect, not one of the well-known players) the game's calendar. Any other difference is a
        # birth year typed by hand: that player is on the roster's calendar like everybody else.
        if years == 0 or (years == moved and w in found['prospect_rows']):
            others[w] = years
    if offset != moved:
        # prospects nobody has a birth date for (a CSV that is gone, a birth year alone) that the update put on the
        # game's calendar
        for w in world.named():
            if w > timeshift.MADE_IDS and w not in found['rows']:
                try:
                    born = players.birth(world, w)
                except (ValueError, KeyError):
                    continue
                if timeshift.added_shifted(world, w, born):
                    others[w] = moved
    if not offset:
        return Calendar('real', 0, others, refs, placed=placed)
    still = [w for w in world.named() if w not in others and timeshift.is_historic(world, w)]
    cal = Calendar('moved', offset, others, refs, still, placed)
    cal.state = 'mixed' if cal.stragglers() else 'moved'
    return cal


def reword(roster, made, message, changes):
    """Give the newest edit of `roster`, which `made` it, other words (My edits, the Help bar, the log)."""
    if not made.get('changed'):
        return made
    step = roster._steps[-1]
    step.message, step.changes = message, changes
    return {**made, 'message': message, 'changes': changes}


def _said(target):
    """The words of the edit that moves to `target` years back."""
    def words(out):
        n = _count(out['shift']['count'])
        return (f'Franchise ages: birth dates of {n} moved to the calendar {target} years back.' if target
                else f'Real birth dates again for {n}.')
    return words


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
        self._measured = (None, None, None)     # (session, (newest edit id, CSV folder), Calendar)
        self._known = {}                        # {player id: (the roster's offset, his years)} of players edited here
        self.report = None                      # what Check found, with the state it was found in

    def roster_changed(self):
        self._measured = (None, None, None)
        self._known = {}
        self.report = None

    # --- the calendar (under ctl.lock) ---------------------------------------------------------------------------------
    def _version(self):
        edits = self.ctl.session.roster.edits()
        return edits[0]['id'] if edits else 0

    def calendar(self):
        s = self.ctl.session
        if s is None:
            return Calendar()
        key = self._version(), self._folder()
        if self._measured[0] is not s or self._measured[1] != key:
            self._measured = (s, key, self.calendar_of(getattr(s.roster, '_world', None)))
        return self._measured[2]

    def remember(self, w):
        """Before an edit of player `w`: his calendar stays the one he is on, though a new name or birth date may make him
        look like he is on another. Under ctl.lock."""
        cal = self.calendar()
        if cal.state != 'unknown':
            self._known[w] = cal.offset, cal.years(w)

    def _folder(self):
        return str((self.ctl.prefs.get('prospectupdate') or {}).get('csv_folder') or '')

    def calendar_of(self, world):
        """The Calendar of any roster world (a trial copy too), with what is remembered here. Under ctl.lock."""
        return self._with_known(measure(world, self._refs(self._folder())))

    def _with_known(self, cal):
        for w, (offset, years) in self._known.items():
            if offset != cal.offset or cal.state == 'unknown':
                continue                        # the roster moved since: he moved with it
            if years == cal.offset:
                cal.others.pop(w, None)
            elif w not in cal.still:
                cal.others[w] = years
        if cal.state in ('moved', 'mixed'):
            cal.state = 'mixed' if cal.stragglers() else 'moved'
        return cal

    def _overrule(self, cal):
        """What is remembered, for the engine's plan."""
        return {w: years for w, (offset, years) in self._known.items() if offset == cal.offset}

    @staticmethod
    def _refs(folder):
        """Whose real birth dates are known: with the player's own prospects CSV folder, its prospects too; and the
        players on the NHL.com prospect lists the prospects update saved."""
        refs = None
        if folder:
            try:
                refs = timeshift.references(prospect_update.load_dataset_with_csv(csv_folder=folder))
            except (OSError, ValueError, core.CoreError):
                pass                            # the Prospects card says what is wrong with the folder
        saved = prospect_rights.saved_births()
        if saved:
            refs = (timeshift.default_references() if refs is None else refs) + timeshift.references(
                dataset=False, extra=saved, anchors=False)
        return refs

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
            return None, 'Pick a roster in Settings first.'
        return c.session, ''

    def _target(self):
        return timeshift.default_offset()

    def _plan(self, target, world=None, cal=None):
        """The engine's plan to `target` years back, for the open roster or for a copy of it (`world` with its own
        `cal`). Under ctl.lock."""
        cal = cal or self.calendar()
        if cal.state == 'unknown':
            raise core.EditError('The app cannot tell which calendar this roster is on, so nothing is moved.')
        return timeshift.plan(world or self.ctl.session.roster._world, target, refs=cal.refs, known=self._overrule(cal))

    def move_on(self, roster, target):
        """Move the birth dates of `roster` (the open one or a trial copy) as one edit: (the plan, the Edit). A player
        whose dates do not fit the save keeps his (the plan's 'blocked'); 'changes' has those who moved. EditError when
        the calendar cannot be told. Under ctl.lock."""
        world = roster._world
        cal = self.calendar_of(world)
        plan = self._plan(target, world, cal)
        made = timeshift.apply_to_roster(roster, target, prospects=False, refs=cal.refs, known=self._overrule(cal),
                                         partial=True, message=_said(target))
        kept = {b['id'] for b in plan['blocked']}
        return {**plan, 'changes': [x for x in plan['changes'] if x['id'] not in kept]}, made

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
        stragglers = cal.stragglers() if cal.state == 'mixed' else 0
        if stragglers and target:
            warnings.append(f"{_count(stragglers)} {'is' if stragglers == 1 else 'are'} still on real birth dates (added "
                            'after the roster was moved). Apply moves them like the rest.')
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
            'are then younger than in real life. Prospects the prospects update put in keep the dates Franchise drafts '
            'them by.',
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
                cal = self.calendar()
                refs, known = cal.refs, self._overrule(cal)
                return c.edit(lambda r: timeshift.apply_to_roster(r, target, prospects=False, refs=refs, known=known,
                                                                   message=_said(target)),
                              tab='patch', in_job=True)

        def done(made):
            self.report = None
            if 'error' not in made:
                c.say(f"{made['message']} Press Save to keep it{', then start a new Franchise' if target else ''}." if made['changed']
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
                text = 'The app cannot tell which birth dates this roster uses, so it leaves them alone.'
            elif cal.state == 'mixed':
                n = cal.stragglers()
                text = f"{_count(n)} added since still {'has' if n == 1 else 'have'} real birth dates. Check, then Apply."
            elif cal.state == 'real':
                text = f'Not applied yet: players are {target} years too young in a new Franchise.'
                if cal.others:
                    text += (f" {_count(len(cal.others), 'prospect')} added by the prospects update "
                             f"{'is' if len(cal.others) == 1 else 'are'} already on Franchise's calendar.")
            elif cal.offset == target:
                tone = 'good'
                text = 'Already applied: ages in a new Franchise match real life. No need to run it again.'
            else:
                text = (f'Birth dates are moved {cal.offset} years back, but this season needs {target}. Check, then '
                        'Apply.')
            return {'open': True, 'busy': busy, 'roster': s.name, 'calendar': cal.state, 'text': text, 'tone': tone,
                    'unsaved': any(not e['undone'] for e in s.pending()),
                    'report': report,
                    'can': {'check': not busy and cal.state != 'unknown',
                            'apply': bool(report and report['move'] and not report['blocked'] and not busy),
                            'back': cal.state in ('moved', 'mixed') and not busy}}
