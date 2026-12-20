"""The Lines tab: the rail's team's lines, special teams, shootout and letters. docs/CONTRACT.md, docs/CORE24.md "Lines".

The page works on a draft: what was changed of a team's lines, kept per team until Apply (also while another team or tab
shows). Apply hands the lines to nhl24_core's set_lines and each letter to edit_player, so every one is a step for Undo and a
line in My edits. "Take back my lines" drops the draft and takes back what was applied and not saved (applied.py).

A place is 'F:0': a unit of the core and the spot in it. The place rules are Overtime's: a player who already has a place in
the same group of units swaps, and a scratched player who comes in takes over every place of the one who goes out.
"""
import nhl24_core as core

from .applied import Applied
from .registry import Part
from .shell import friendly_date

TAB = 'lines'
BASE = ('F', 'D', 'G')                  # who holds a place in these dresses, each once
EVEN, LETTERS = 'even', 'letters'
PAGES = (('even', 'Even strength'), ('pp', 'Power play'), ('pk', 'Penalty kill'), ('4v4', '4 on 4'), ('3v3', '3 on 3'),
         ('extra', 'Extra attacker'), ('shootout', 'Shootout'), (LETTERS, 'Letters'))
NOTES = {
    'even': 'Who dresses and who plays together at five on five. A player you bring in takes every place of the one who '
            'goes out.',
    'pp': 'The units the game sends out with a man more.',
    'pk': 'The units the game sends out a man or two short.',
    '4v4': 'The units for four on four.',
    '3v3': 'The units for three on three.',
    'extra': 'Who comes on when the goalie is pulled.',
    'shootout': 'The shooters in the order they shoot.',
    LETTERS: 'Pick C, A or none for each player. A new C takes the C from the old one. A team wears at most three letters.',
}
DEAL = {'even': 'Deal all lines again', 'pp': 'Deal the power play again', 'pk': 'Deal the penalty kill again',
        '4v4': 'Deal 4 on 4 again', '3v3': 'Deal 3 on 3 again', 'extra': 'Deal the extra attackers again',
        'shootout': 'Deal the shootout again'}
# unit key -> (title on the page, the unit in a sentence)
TITLES = {'XA': ('Extra attackers', ''), 'SO': ('Shooters', '')}
for _n, _key in enumerate(('PP1', 'PP2'), 1):
    TITLES[_key] = f'Unit {_n}: 5 men', f'power play unit {_n}'
for _n, _key in enumerate(('PP4A', 'PP4B'), 1):
    TITLES[_key] = f'Unit {_n}: 4 men', f'4-man power play unit {_n}'
for _n in (1, 2, 3):
    TITLES[f'PK{_n}'] = f'Unit {_n}: 4 men', f'penalty kill unit {_n}'
    TITLES[f'PM{_n}'] = f'Unit {_n}: 3 men', f'3-man penalty kill unit {_n}'
    TITLES[f'V4{_n}'] = f'Unit {_n}', f'4 on 4 unit {_n}'
    TITLES[f'V3{_n}'] = f'Unit {_n}', f'3 on 3 unit {_n}'
WORDS = {'LW': 'left wing', 'C': 'centre', 'RW': 'right wing', 'LD': 'left defence', 'RD': 'right defence'}
ORDER = ('LW', 'C', 'RW', 'LD', 'RD')   # how a unit reads on the page
POSITIONS = {'C': 0, 'LW': 1, 'RW': 2, 'LD': 3, 'RD': 3, 'G': 4}
MOST_LETTERS = 3
# the update's switches for one club's lines and nothing else (docs/CORE24.md)
ONLY_LINES = {'moves': False, 'create': False, 'releases': False, 'numbers': False, 'letters': False, 'lines': True,
              'ahl': False, 'ahl_create': False}
NO_TEAM = 'Pick a team in the list first.'
NO_PLACE = 'There is no such place here.'


def show_units(units):
    """The core's units as the page shows them: {page: [{title, slots: [(place, label, the place in words)]}]}."""
    out = {}
    for u in units:
        key = u['key']
        slots = [(f'{key}:{i}', s['label'], s['position']) for i, s in enumerate(u['slots'])]
        page = out.setdefault(u['tab'], [])
        if key in ('F', 'D'):
            size, title = (3, 'Forward line') if key == 'F' else (2, 'Defence pair')
            for n in range(len(slots) // size):
                name = f'{title} {n + 1}'
                page.append({'title': name, 'slots': [
                    (place, want, f'{WORDS[want]} on {name[0].lower()}{name[1:]}')
                    for place, _label, want in slots[n * size:n * size + size]]})
        elif key == 'G':
            page.append({'title': 'Goalies', 'slots': [
                (place, label, f'{label.lower()} goalie'.replace('starter', 'starting')) for place, label, _want in slots]})
        elif key in ('XA', 'SO'):
            page.append({'title': TITLES[key][0], 'slots': [
                (place, label, label.lower().replace('attacker', 'extra attacker')) for place, label, _want in slots]})
        else:
            title, words = TITLES[key]
            page.append({'title': title, 'slots': [
                (place, want, f'{WORDS[want]} on {words}')
                for place, _label, want in sorted(slots, key=lambda s: ORDER.index(s[2]))]})
    return out


def flat(units):
    """{place: player} of {unit: [players]}."""
    return {f'{k}:{i}': w for k, row in units.items() for i, w in enumerate(row)}


def whole(units):
    return all(w is not None for row in units.values() for w in row)


def dressed_of(units):
    return {w for k in BASE for w in units[k] if w is not None}


def group_of(units, key):
    """The units of which a player holds one place: the lineup, or those of the same kind (both power play units). The unit
    of the place itself comes first."""
    def kind(k):
        return 'lineup' if k in BASE else 'PP4' if k.startswith('PP4') else k[:2]
    return sorted((k for k in units if kind(k) == kind(key)), key=lambda k: k != key)


def put(units, place, who):
    """Put a player in a place of a draft ({unit: [players]}, changed here), by Overtime's rules."""
    key, i = place.split(':')
    i = int(i)
    had = units[key][i]
    if had == who:
        return
    spot = next(((k, n) for k in group_of(units, key) for n, w in enumerate(units[k]) if w == who), None)
    comes_in = key in BASE and spot is None
    units[key][i] = who
    if spot:
        k, n = spot
        if k == key or k in BASE or had not in units[k]:
            units[k][n] = had               # they swap (but nobody gets two places of one unit)
    elif comes_in and key != 'G' and had not in dressed_of(units):      # a broken team may hold somebody twice
        for k, row in units.items():
            units[k] = [who if w == had else w for w in row]


class LinesCtl(Part):
    SLICES = {'lines': 'view'}
    CALLS = {'lines_page': 'set_page', 'lines_slot': 'pick', 'lines_set': 'set_slot', 'lines_letter': 'set_letter',
             'lines_apply': 'apply', 'lines_undo': 'take_back', 'lines_deal': 'deal', 'lines_repair': 'repair',
             'lines_fill': 'fill'}
    TAB = TAB
    rail_unit = 'dressed'

    def __init__(self, ctl):
        super().__init__(ctl)
        self.page = EVEN
        self.applied = Applied(ctl)
        self._forget()

    def _forget(self):
        self.picked = None
        self.held = {}              # team -> {'places': {place: player}, 'letters': {player: letter}}: not applied yet
        self.over = {}              # team -> the lines the draft was made on
        self._read = (None, {})     # (the roster's state, {question: what the core said})

    # --- the rail ------------------------------------------------------------------------------------------------------
    def follow(self, team):
        self.picked = None
        self.ctl.changed('lines')

    def roster_changed(self):
        self._forget()
        self.applied.reset()

    def dirty(self, team):
        return self.touched(team)

    def drafts(self):
        with self.ctl.lock:
            codes = [self.ctl.rail.chip(t)['code'] for t in list(self.held) if self.touched(t)]
        return f"Lines not applied yet: {', '.join(codes)}." if codes else ''

    def rail_number(self, team):
        """How many players the team dresses."""
        c = self.ctl
        if team['id'] == 0:
            return {'text': '', 'tip': 'Free agents have no lines'}
        rows = self._once(('league', c.league), lambda: {t['number']: t for t in c.session.roster.teams(c.league)})
        t = rows.get(team['id'])
        if t is None or not t['lines_editable']:
            return None
        broken = t['problems']
        return {'text': str(t['dressed_skaters'] + t['dressed_goalies']), 'tone': 'caution' if broken else '',
                'tip': ' '.join(broken) or 'dressed'}

    # --- the open roster (under ctl.lock) --------------------------------------------------------------------------------
    def _once(self, key, read):
        """Ask the core once for each state of the open roster."""
        s = self.ctl.session
        state = id(s), tuple(e['id'] for e in s.roster.edits())
        if self._read[0] != state:
            self._read = (state, {})
        known = self._read[1]
        if key not in known:
            known[key] = read()
        return known[key]

    def base(self, team):
        """What the roster holds: the core's lines(team) with `units` as {key: [player or None]} (every unit, with empty places
        when the lines cannot be read), `shown` (show_units), `letters` {player: letter} and `owned`: the skaters whose
        letter is this team's (a national team's players wear their club's)."""
        def read():
            roster = self.ctl.session.roster
            d = roster.lines(team)
            layout = d['units'] or [dict(u, players=[None] * len(u['slots'])) for u in self._layout()]
            own = {p['id'] for p in roster.team(team)['players'] if p['team'] == team}
            return {**d, 'units': {u['key']: list(u['players']) for u in layout}, 'shown': show_units(layout),
                    'owned': {p['id'] for p in d['players'] if p['group'] != 'G' and p['id'] in own},
                    'letters': {p['id']: p['letter'] for p in d['players']}}
        return self._once(('team', team), read)

    def _layout(self):
        """The units of a team whose lines can be read: every team has the same ones."""
        def read():
            roster = self.ctl.session.roster
            for league in roster.leagues():
                for t in roster.teams(league['key']) if league['lines_editable'] else ():
                    units = roster.lines(t['number'])['units']
                    if units:
                        return units
            return []
        return self._once('layout', read)

    def why(self, team):
        """Why the tab cannot show a team's lines, or ''."""
        why = self.ctl.rail.why()
        if why:
            return why
        if team == 0:
            return 'Free agents have no lines. Pick a team in the list.'
        d = self.base(team)
        return '' if d['editable'] else d['problem']

    def draft(self, team):
        """({unit: [players]}, {player: letter}): the team's lines with what is not applied yet on them. When the roster changed
        under a draft it is kept as long as it still fits; one that does not is dropped, and the Help bar says so."""
        d, held = self.base(team), self.held.get(team)
        units, letters = {k: list(v) for k, v in d['units'].items()}, dict(d['letters'])
        if not held:
            return units, letters
        for place, w in held['places'].items():
            k, i = place.split(':')
            units[k][int(i)] = w
        letters.update(held['letters'])
        now = d['units'], d['letters']
        if self.over.get(team) != now:
            if not self._sound(d, units, letters):
                del self.held[team]
                self.picked = None
                name = self.ctl.rail.chip(team)['name']
                self.ctl.say(f'{name}: the roster changed under your lines, so the ones you had not applied were dropped.',
                             'caution')
                return self.draft(team)
            self.over[team] = now
        return units, letters

    @staticmethod
    def _sound(d, units, letters):
        """The core would take these lines and letters."""
        goalie = {p['id']: p['group'] == 'G' for p in d['players']}
        base = [w for k in BASE for w in units[k]]
        return (whole(units) and len(set(base)) == len(base)
                and all(w in goalie and goalie[w] == (k == 'G') for k, row in units.items() for w in row)
                and all(w in base for row in units.values() for w in row)
                and all(len(set(row)) == len(row) for row in units.values())
                and set(letters) == set(d['letters'])
                and (letters == d['letters'] or sum(map(bool, letters.values())) <= MOST_LETTERS))

    def hold(self, team, units, letters):
        """Keep what differs from the roster as the team's draft."""
        d = self.base(team)
        was = flat(d['units'])
        held = {'places': {p: w for p, w in flat(units).items() if w != was[p]},
                'letters': {w: x for w, x in letters.items() if x != d['letters'][w]}}
        self.picked = None
        if held['places'] or held['letters']:
            self.held[team], self.over[team] = held, (d['units'], d['letters'])
        else:
            self.held.pop(team, None)

    def touched(self, team):
        if self.ctl.session is None or team not in self.held:
            return False
        d, (units, letters) = self.base(team), self.draft(team)
        return units != d['units'] or letters != d['letters']

    # --- the slice -----------------------------------------------------------------------------------------------------
    def view(self):
        c = self.ctl
        with c.lock:
            team = c.team
            chip = c.rail.chip(team)
            out = {'team': chip, 'why': self.why(team)}
            if out['why']:
                return out
            d, touched = self.base(team), self.touched(team)
            units, letters = self.draft(team)
            mine = bool(self.applied.net(team))
            pages = [p for p in PAGES if p[0] != LETTERS or d['owned']]
            page = self.page if self.page in dict(pages) else EVEN
            out.update(busy=bool(c.busy), title=f"{chip['name']}: lines", page=page,
                       pages=[{'value': k, 'label': v} for k, v in pages],
                       note=NOTES[page], touched=touched, mine=mine, can_undo=mine or touched, can_apply=touched,
                       can_fill=1 <= team <= 32, deal=DEAL.get(page, ''), broken=self._broken(team, d),
                       shown=whole(units))
            return {**out, **self._page(d, page, units, letters)} if out['shown'] else out

    def _broken(self, team, d):
        """What is wrong with the lines in the roster itself, and what Repair would do; None when they are fine."""
        said = list(d['team']['problems']) or ([d['problem']] if d['problem'] else [])
        if not said:
            return None
        roster = self.ctl.session.roster

        def dealable():
            try:
                return bool(roster.auto_lines(team))
            except core.EditError:
                return False
        plan = self._once(('repair', team), lambda: roster.repair_preview(team))
        return {'problems': said, 'can_deal': self._once(('deal', team), dealable), 'can_repair': plan['can_repair'], 'steps': plan['steps'][:8],
                'more': max(0, len(plan['steps']) - 8), 'reason': plan['reason']}

    def _page(self, d, page, units, letters):
        now, was, pick = flat(units), flat(d['units']), self.picked
        people = {p['id']: p for p in d['players']}

        def card(w):
            p = people.get(w)
            return {k: p[k] for k in ('id', 'name', 'position', 'hand', 'overall')} if p else None
        here, line, everywhere, picked_words = {}, {}, {}, ''
        for tab, shown in d['shown'].items():
            for u in shown:
                for place, label, words in u['slots']:
                    w = now[place]
                    if tab == page:
                        here.setdefault(w, []).append(f"{u['title']} · {label}")
                    if tab == EVEN:
                        line.setdefault(w, []).append(f"{u['title']} · {label}")
                    everywhere.setdefault(w, []).append(words)
                    if place == pick:
                        picked_words = words
        dressed = dressed_of(units)
        players = []
        for p in d['players']:
            w = p['id']
            if page == LETTERS and w not in d['owned']:
                continue
            fits, why = self._fits(pick, p, dressed, now)
            players.append({**card(w), 'dressed': w in dressed, 'letter': letters[w],
                            'letter_changed': letters[w] != d['letters'][w], 'places': here.get(w) or line.get(w, []),
                            'other': w not in here, 'all': ', '.join(everywhere.get(w, [])), 'fits': fits, 'why': why,
                            'here': bool(pick) and now.get(pick) == w})
        players.sort(key=lambda p: (not p['dressed'], POSITIONS.get(p['position'], 5), -(p['overall'] or 0), p['name']))
        return {'units': [{'title': u['title'], 'slots': [
                    {'place': place, 'label': label, 'words': words, 'player': card(now[place]), 'picked': place == pick,
                     'changed': now[place] != was[place]} for place, label, words in u['slots']]}
                    for u in d['shown'].get(page, [])],
                'players': players, 'picked': pick, 'picked_words': picked_words, 'dressed': len(dressed)}

    @staticmethod
    def _fits(pick, p, dressed, now):
        """(whether a player can take the place picked, why not)."""
        if not pick:
            return False, ''
        if now.get(pick) == p['id']:
            return False, 'Plays here now.'
        key = pick.split(':')[0]
        if key == 'G' and p['group'] != 'G':
            return False, 'Only goalies play in this place.'
        if key != 'G' and p['group'] == 'G':
            return False, 'Goalies play only in goal.'
        if key not in BASE and p['id'] not in dressed:
            return False, 'Scratched: needs a place on the Even strength page first.'
        return True, ''

    # --- the draft -----------------------------------------------------------------------------------------------------
    def refuse(self, text, tone='caution'):
        self.ctl.say(text, tone)
        return {'error': text}

    def _changed(self):
        self.ctl.changed('lines', 'rail')

    def _ready(self):
        """Why the rail's team cannot be edited now, or ''. Under ctl.lock."""
        c = self.ctl
        return NO_TEAM if c.session is None or c.team is None else self.why(c.team)

    def set_page(self, page):
        if page not in dict(PAGES):
            return {'error': 'There is no such page.'}
        self.page, self.picked = page, None
        self.ctl.changed('lines')
        return None

    def pick(self, place):
        """Pick a place (the same again lets go of it)."""
        with self.ctl.lock:
            if self._ready() or place not in flat(self.base(self.ctl.team)['units']):
                return {'error': NO_PLACE}
            self.picked = None if self.picked == place else place
        self.ctl.changed('lines')
        return None

    def set_slot(self, place, who):
        """Put a player in a place of the draft."""
        c = self.ctl
        with c.lock:
            why = self._ready()
            if why:
                return self.refuse(why)
            units, letters = self.draft(c.team)
            now = flat(units)
            if place not in now or not whole(units):
                return self.refuse(NO_PLACE)
            p = next((p for p in self.base(c.team)['players'] if p['id'] == who), None)
            if p is None:
                return self.refuse('That player is not on this team.')
            if now[place] != who:
                fits, why = self._fits(place, p, dressed_of(units), now)
                if not fits:
                    return self.refuse(f"{p['name']}: {why[0].lower()}{why[1:]}")
            put(units, place, who)
            self.hold(c.team, units, letters)
        self._changed()
        return None

    def set_letter(self, who, letter):
        """A player's letter in the draft: 'C', 'A' or ''. A new C takes it from the old one."""
        c = self.ctl
        with c.lock:
            why = self._ready()
            if why:
                return self.refuse(why)
            if who not in self.base(c.team)['owned'] or letter not in ('C', 'A', ''):
                return self.refuse('Pick C, A or none for a skater of this team.')
            units, letters = self.draft(c.team)
            if letter == 'C':
                letters = {w: '' if x == 'C' else x for w, x in letters.items()}
            others = sum(1 for w, x in letters.items() if x and w != who)
            if letter and others >= MOST_LETTERS:
                return self.refuse(f'{others} players wear a letter already. Take one off first.')
            letters[who] = letter
            self.hold(c.team, units, letters)
        self._changed()
        return None

    # --- dealing -------------------------------------------------------------------------------------------------------
    def deal(self):
        """Deal the page's places again by ratings, into the draft. Even strength deals every place, after a question."""
        c = self.ctl
        with c.lock:
            why = self._ready()
            if why:
                return self.refuse(why)
            session, team, page, name = c.session, c.team, self.page, c.rail.chip(c.team)['name']
            every = page in (EVEN, LETTERS) or not whole(self.draft(team)[0])
        if not every:
            return self._deal(session, team, page)
        c.shell.ask('Deal all lines again?', [
            f'Every place on every page of {name} is dealt again by ratings, and the best 20 players dress. Letters stay.',
            'The roster is not changed until you press Apply.'],
            [('Deal them again', 'deal', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'deal': lambda: self._deal(session, team, EVEN)})
        return None

    def _deal(self, session, team, page):
        c = self.ctl
        with c.lock:
            if c.session is not session:
                return None
            old = self.base(team)['units']
            units, letters = self.draft(team)
            before = {k: list(v) for k, v in units.items()}
            keys = None if page == EVEN else [u['key'] for u in self._layout() if u['tab'] == page]
            try:
                dealt = session.roster.auto_lines(team, keys)['units']
            except core.CoreError as err:
                return self.refuse(str(err), 'bad')
            if page != EVEN:            # the core deals from who dresses in the roster: the draft's newcomers stand in
                was, now = dressed_of(old), dressed_of(units)
                heirs = {a: b for k in BASE for a, b in zip(old[k], units[k]) if a not in now and b not in was}
                rest = [w for w in sorted(now - was) if w not in heirs.values()]
                heirs.update(zip((w for w in sorted(was - now) if w not in heirs), rest))
                dealt = {k: [heirs.get(w, w) for w in row] for k, row in dealt.items()}
            units.update(dealt)
            self.hold(team, units, letters)
        what = 'Every line is' if page == EVEN else f'{dict(PAGES)[page]} is'
        c.say(f'{what} dealt again by ratings. Check it, then Apply.' if units != before
              else 'Dealt again by ratings: nothing changed.')
        self._changed()
        return None

    # --- the roster ----------------------------------------------------------------------------------------------------
    def _values(self, team):
        """{key: value} of everything this tab can change of a team, as the roster holds it."""
        d = self.base(team)
        return {**flat(d['units']), **{('letter', w): x for w, x in d['letters'].items()}}

    def _edit(self, work, team, in_job=False):
        """One edit of the open roster, remembered for Take back my lines."""
        before = self._values(team)
        made = self.ctl.edit(work, team=team, tab=TAB, in_job=in_job)
        if 'error' not in made and made['changed']:
            self.applied.note(made, before, self._values(team))
        return made

    def _write(self, team, units, letters):
        """Make the roster hold these lines and letters: an edit for the lines and one for each letter. None, or {'error': text}
        with nothing changed."""
        d = self.base(team)
        wanted = {k: row for k, row in units.items() if row != d['units'][k]}
        lettered = [(w, x) for w, x in letters.items() if x != d['letters'][w]]
        if any(x == 'C' for _w, x in lettered):         # the core takes the C off the old captain itself
            lettered = [(w, x) for w, x in lettered if x or d['letters'][w] != 'C']
        # letters come off first and the C goes last: there are never too many on the way
        lettered.sort(key=lambda t: ('', 'A', 'C').index(t[1]))
        steps = [lambda r: r.set_lines(team, wanted)] if wanted else []
        steps += [lambda r, w=w, x=x: r.edit_player(w, {'letter': x}) for w, x in lettered]
        done = 0
        for step in steps:
            made = self._edit(step, team)
            if 'error' in made:
                for _ in range(done):
                    self.ctl.parts['save'].undo()
                return self.refuse(made['error'], 'bad')
            done += bool(made['changed'])
        return None

    def apply(self):
        c = self.ctl
        with c.lock:
            why = self._ready()
            if why:
                return self.refuse(why)
            team = c.team
            if not self.touched(team):
                return self.refuse('Nothing to apply: change a place or a letter first.', 'info')
            if c.busy:
                return self.refuse(f'Wait for this to finish first: {c.busy}')
            units, letters = self.draft(team)
            held = self.held.pop(team)
            reply = self._write(team, units, letters)
            if reply:
                self.held[team] = held
                self._changed()
                return reply
            self.picked = None
            name = c.rail.chip(team)['name']
        c.say(f'{name}: lines applied. Save the roster to keep them.', 'good')
        self._changed()
        return None

    def take_back(self):
        """Drop the draft, and take back this team's applied lines that are not saved yet."""
        c = self.ctl
        with c.lock:
            if c.session is None or c.team is None:
                return self.refuse(NO_TEAM)
            if c.busy:
                return self.refuse(f'Wait for this to finish first: {c.busy}')
            team, touched = c.team, self.touched(c.team)
            held = self.held.pop(team, None)
            self.picked = None
            back = self.applied.take_back(team, lambda net: self._restore(team, net))
            if isinstance(back, dict):
                if held:
                    self.held[team] = held
                self._changed()
                return back
        if back == 'nothing':
            c.say('Your changes are dropped.' if touched else 'Nothing to take back on this team.')
        else:
            c.say("Your lines are taken back. The team plays the roster's lines again.")
        self._changed()
        return None

    def _restore(self, team, net):
        """Put the values of {key: (old, new)} back where the roster still holds the new one."""
        d, now = self.base(team), self._values(team)
        units, letters = {k: list(v) for k, v in d['units'].items()}, dict(d['letters'])
        for key, (old, new) in net.items():
            if now.get(key) != new:
                continue                        # changed again since, by another edit: that one stays
            if isinstance(key, tuple):
                letters[key[1]] = old or ''
            else:
                k, i = key.split(':')
                units[k][int(i)] = old
        if not self._sound(d, units, letters):
            return self.refuse('Other edits changed this team since, so your lines cannot be taken back alone. '
                               'Undo in My edits takes the edits back one by one.')
        return self._write(team, units, letters)

    def repair(self):
        """The core's repair: only what is broken is dealt again."""
        c = self.ctl
        with c.lock:
            why = self._ready()
            if why:
                return self.refuse(why)
            team = c.team
            made = self._edit(lambda r: r.repair_lines(team), team)
            if 'error' in made:
                return made
            self.held.pop(team, None)
            self.picked = None
        self._changed()
        return None

    # --- Daily Faceoff ---------------------------------------------------------------------------------------------------
    @staticmethod
    def _preview(session, team):
        """The core's preview of one club's lines, from what is downloaded. Under ctl.lock."""
        return session.roster.preview_update(ONLY_LINES, refresh=False, teams=[team])

    def _give_back(self, session):
        """The core remembers one preview. After this tab's, the Patch tab's comparison is made again: its Apply needs it."""
        patch = self.ctl.parts['rosterupdate']
        if patch.plan:
            patch._compare(session, patch.options())
            self.ctl.changed('rosterupdate', 'rosterupdate_list')

    def fill(self):
        """Look up the club's lines at Daily Faceoff, say what would change and ask. Nothing is changed before the answer."""
        c = self.ctl
        with c.lock:
            why = self._ready()
            if why:
                return self.refuse(why)
            session, team, name, folder = c.session, c.team, c.rail.chip(c.team)['name'], c.session.folder
        if not 1 <= team <= 32:
            return self.refuse('Daily Faceoff has the NHL clubs only.')

        def progress(text, done, total):
            c.say(f'{text}...', 'info', done / total if total else -1)

        def work():
            # the download runs on a copy read for it alone, so the open roster stays free
            got = core.open_folder(folder).preview_update(ONLY_LINES, refresh=True, teams=[team], progress=progress)
            with c.lock:
                if c.session is not session:
                    return None
                try:
                    plan = self._preview(session, team)
                finally:
                    self._give_back(session)
            return plan, next(s for s in got['sources'] if s['key'] == 'lines')

        def done(result):
            if result is not None:
                self._ask_fill(session, team, name, *result)
        c.job(f"Getting Daily Faceoff's lines for {name}...", work, done, expected=(core.CoreError,))
        return None

    def _ask_fill(self, session, team, name, plan, source):
        c = self.ctl
        found = plan['changes'] + plan['conflicts']
        if 'Missing:' in source['problem']:
            c.say(f"Daily Faceoff has no lines for {name} right now. {source['problem'].split(' Missing:')[0]}", 'caution')
            return
        if not found:
            c.say(f"{name} has Daily Faceoff's lines already.", 'good')
            return
        lines = [f"{name}: {x['text']}." for x in found]
        if source['problem']:
            lines.append(f"{source['problem']} It is from {friendly_date(source['as_of'])}.")
        lines.append('Places the site does not list stay as they are. A player who does not dress any more is replaced by '
                     'the one who comes in.')
        with c.lock:
            if self.touched(team):
                lines.append('Your changes on this team that are not applied are dropped.')
        lines.append('Take back my lines puts the old ones back, until you save.')
        c.say('')                               # not the download's last word
        c.shell.ask('Fill from Daily Faceoff?', lines, [('Put them in', 'fill', 'primary'), ('Cancel', 'cancel', 'plain')],
                    {'fill': lambda: self._fill(session, team, name)})

    def _fill(self, session, team, name):
        c = self.ctl

        def work():
            with c.lock:
                if c.session is not session:
                    return None
                try:
                    keys = [x['key'] for x in self._preview(session, team)['conflicts']]    # set by hand: just asked about
                    made = self._edit(lambda r: r.apply_update(take=keys), team, in_job=True)
                finally:
                    self._give_back(session)
                if 'error' in made:
                    raise core.EditError(made['error'])
                self.held.pop(team, None)
                self.picked = None
            return made

        def done(made):
            if made is not None:
                c.say(f"{name} plays Daily Faceoff's lines. Save the roster to keep them." if made['changed']
                      else f"{name} has Daily Faceoff's lines already.", 'good')
            self._changed()
        c.job(f"Putting in {name}'s lines...", work, done, expected=(core.CoreError,))
        return None
