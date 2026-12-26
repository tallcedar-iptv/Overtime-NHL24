"""Many made-up rosters and made-up real lists: one update is enough. No save is needed: the planning runs on a small
stand-in for the open roster (clubs, players, numbers), with lines, letters and ratings off."""
import copy
import os
import random
from types import SimpleNamespace

import pytest

from nhl24_core import players, sources, update
from nhl24_core.errors import EditError
from nhl24_core.world import CODES, NUMBERS

SEEDS = int(os.environ.get('OT24_PROPERTY_SEEDS', 60))
ON = {'moves': True, 'create': True, 'releases': True, 'numbers': True, 'letters': False, 'lines': False, 'ahl': True,
      'ahl_create': True, 'ratings': False, 'contracts': False}
NHL = [NUMBERS[c] for c in sources.CLUBS]
AHL = range(37, 69)
NEED = update.NEED
POSITION = {'F': ('C', 'LW', 'RW'), 'D': ('LD', 'RD'), 'G': ('G',)}


class Fake:
    """What update.Run reads and changes of a World."""

    def __init__(self):
        self.player, self.teams = {}, {n: [] for n in (*NHL, *AHL)}
        self.rated = {}
        self.fields = {'ubPc': {}}

    def add(self, position, birth, overall, number=0, jersey=0, first=None, last=None):
        w = len(self.player) + 1
        self.player[w] = {'position': position, 'birth': birth, 'club': 0, 'sVRt': jersey,
                          'first': first or f'First{w}', 'last': last or f'Last{w}'}
        self.rated[w] = overall
        if number:
            self.join(w, number)
        return w

    def named(self):
        return list(self.player)

    def first(self, w):
        return self.player[w]['first']

    def last(self, w):
        return self.player[w]['last']

    def name(self, w):
        return f'{self.first(w)} {self.last(w)}'

    def position(self, w):
        return self.player[w]['position']

    def group(self, w):
        return update.group(self.position(w))

    def club(self, w):
        return self.player[w]['club']

    def overall(self, w):
        return self.rated[w]

    def bio(self, w, tag):
        p = self.player[w]
        y, m, d = map(int, p['birth'].split('-'))
        return {'qFnd': y - 1900, 'JKLp': m - 1, 'Kswi': d - 1, 'sVRt': p['sVRt']}[tag]

    def league(self, number):
        return SimpleNamespace(roster_rules=True, playable=False, key='nhl' if number <= 32 else 'ahl', name='AHL')

    def team_name(self, number):
        return 'Free agents' if not number else f'Club{number:02d}x'

    where = team_name

    def members(self, number):
        return {w: self.teams[number][i] for i, w in enumerate(row['w'] for row in self.teams[number])}

    def club_row(self, w):
        return next((row for row in self.teams.get(self.club(w), ()) if row['w'] == w), None)

    def drop_strays(self, numbers):
        return []

    def leave(self, w):
        if self.club(w):
            self.teams[self.club(w)].remove(self.club_row(w))
        self.player[w]['club'] = 0

    def join(self, w, number):
        if len(self.teams[number]) >= update.ROW_LIMIT:
            raise EditError(f'{self.team_name(number)} is full')
        self.player[w]['club'] = number
        self.teams[number].append({'w': w, 'sVRt': self.player[w]['sVRt'], 'mCcl': 0})

    def set_number(self, w, n):
        self.player[w]['sVRt'] = n
        if self.club(w):
            self.club_row(w)['sVRt'] = n

    def set_bio(self, w, tag, value):
        assert tag == 'sVRt'
        self.set_number(w, value)


def create(world, spec):
    if len(spec['last']) > 24:
        raise EditError('Last name is too long.')
    return world.add(spec['position'], spec['birth'], spec['overall'], first=spec['first'], last=spec['last'])


def listing(world, w, **kw):
    p = world.player[w]
    return {'nhl': w, 'first': p['first'], 'last': p['last'], 'birth': p['birth'], 'number': p['sVRt'],
            'position': {'LW': 'L', 'RW': 'R', 'LD': 'D', 'RD': 'D'}.get(p['position'], p['position']), 'hand': 'L',
            'height': 72, 'weight': 190, 'country': '', 'birthplace': '', **kw}


def birth(rng):
    return f'{rng.randint(1986, 2006)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}'


def made_up(seed):
    """(world, data, hand): a roster with short, full and overfull clubs, and real lists that differ from it."""
    rng = random.Random(seed)
    world = Fake()
    for number in (*NHL, *AHL):
        jerseys = rng.sample(range(1, 99), 45)
        for g, need in NEED.items():
            for _ in range(max(0, need + rng.choice((-2, -1, 0, 0, 0, 1, 2)))):
                world.add(rng.choice(POSITION[g]), birth(rng), rng.randint(60, 90), number, jerseys.pop())
    for _ in range(rng.choice((150, 250, 400))):               # plenty, as in a real roster
        world.add(rng.choice((*POSITION['F'], *POSITION['D'], 'G')), birth(rng), rng.randint(55, 75))
    lists = {n: [listing(world, row['w']) for row in world.teams[n]] for n in (*NHL, *AHL)}
    for _ in range(rng.randint(5, 150)):
        n = rng.choice((*NHL, *AHL))
        what = rng.random()
        if what < .3 and lists[n]:                              # gone from every list
            lists[n].remove(rng.choice(lists[n]))
        elif what < .65 and lists[n]:                           # on another club's list
            p = rng.choice(lists[n])
            lists[n].remove(p)
            lists[rng.choice((*NHL, *AHL))].append(p)
        elif what < .75:                                        # a free agent signs
            free = [w for w in world.player if not world.club(w)]
            if free:
                lists[n].append(listing(world, rng.choice(free)))
        elif what < .9:                                         # somebody new, some the game cannot keep
            k = rng.randrange(10 ** 6)
            word = lambda: ''.join(rng.choice('bdfgklmnprtv') + rng.choice('aeiou') for _ in range(4)).title()
            position = rng.choice(('C', 'L', 'R', 'D', 'G', 'G'))
            lists[n].append({'nhl': 10 ** 7 + k, 'first': word(), 'birth': birth(rng) if rng.random() < .8 else '2001-01-01',
                             'last': word() + ('z' * 30 if rng.random() < .2 else ''), 'number': rng.randint(1, 98),
                             'position': position, 'hand': 'R', 'height': 72, 'weight': 190, 'country': '',
                             'birthplace': ''})
        elif what < .95 and lists[n]:                           # the same man on two lists
            lists[rng.choice((*NHL, *AHL))].append(dict(rng.choice(lists[n])))
        elif lists[n]:                                          # another number
            rng.choice(lists[n])['number'] = rng.randint(1, 98)
    data = {'nhl': {c: lists[NUMBERS[c]] for c in sources.CLUBS}, 'stats': {}, 'letters': {},
            'lines': {c: {'players': [], 'updated': ''} for c in sources.CLUBS},
            'ahl': {f'{world.team_name(n)} hockey': lists[n] for n in AHL}}
    hand = {'club': set(), 'number': set(), 'letter': set(), 'lines': set()}
    for w in rng.sample([w for w in world.player if world.club(w)], rng.choice((0, 0, 3, 25))):
        world.leave(w)                                          # moved by hand
        to = rng.choice((0, *NHL, *AHL))
        if to and len(world.teams[to]) < update.ROW_LIMIT:
            world.join(w, to)
        hand['club'].add(w)
    return world, data, hand


def run(world, data, hand, skip=(), take=()):
    return update.Run(world, data, ON, list(sources.CLUBS), hand, skip, take).run()


def applied(run_, skip, take):
    return [c for c in run_.changes if c['key'] not in skip] + [c for c in run_.conflicts if c['key'] in take]


def shown(run_):
    return [(c['key'], c['text']) for c in run_.changes]


@pytest.fixture(autouse=True)
def stand_in(monkeypatch):
    monkeypatch.setattr(players, 'create', create)
    monkeypatch.setattr(players, 'position_of',
                        lambda p: {'L': 'LW', 'R': 'RW', 'F': 'C', 'D': 'LD'}.get(p['position'], p['position']))


@pytest.mark.parametrize('seed', range(SEEDS))
def test_one_update_is_enough(seed):
    world, data, hand = made_up(seed)
    preview = run(copy.deepcopy(world), data, hand)
    made = run(world, data, hand)
    assert shown(made) == shown(preview)                        # what is shown is what is done
    again = run(copy.deepcopy(world), data, hand)
    assert shown(again) == []
    assert {c['key'] for c in again.conflicts} <= {c['key'] for c in preview.conflicts}


@pytest.mark.parametrize('seed', range(SEEDS))
def test_unticked_rows_stay_and_nothing_else_comes_back(seed):
    world, data, hand = made_up(seed)
    rng = random.Random(seed + 1)
    preview = run(copy.deepcopy(world), data, hand)
    offered = {c['key'] for c in preview.changes}
    skip = {k for k in offered if rng.random() < rng.choice((.02, .2, .7))}
    made = run(world, data, hand, skip)
    # only what was shown is done, apart from the fill-ins and numbers a club needs because of what was left
    assert all(c['key'].startswith(('fill:', 'number:')) for c in applied(made, skip, ()) if c['key'] not in offered)
    # and taking everything after all finishes the job
    run(world, data, hand)
    assert shown(run(copy.deepcopy(world), data, hand)) == []


@pytest.mark.parametrize('seed', range(SEEDS))
def test_taken_conflicts_converge_too(seed):
    world, data, hand = made_up(seed)
    preview = run(copy.deepcopy(world), data, hand)
    take = {c['key'] for c in preview.conflicts}
    made = run(world, data, hand, take=take)
    hand = {**hand, 'club': hand['club'] - made.unhand['club']}    # as the app remembers it
    again = run(copy.deepcopy(world), data, hand)
    # when the made-up free agents ran out, a player just taken off his club can be signed for one still short
    released = {int(k.split(':')[1]) for k in take}
    assert [c for c in again.changes if c['id'] not in released] == []
