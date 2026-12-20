"""Lines: which player holds which of a team's line spots.

A line spot is one bit of a roster row; on a sound team every spot is held by exactly one row, and the 20 players who
hold the even-strength and goalie spots are the dressed ones. What each bit means comes from hilals' roster tool
(slotmap.py, read from the game's own line screens).
"""
from collections import Counter
from dataclasses import dataclass

from .errors import EditError
from .vendor.rostertool import eaattr, slotmap
from .world import group

DRESSED = 'hSZj'
BASE = ('F', 'D', 'G')
_TABS = {'EVF': 'even', 'EVD': 'even', 'PP': 'pp', 'PK': 'pk', 'PM': 'pk', 'V4': '4v4', 'V3': '3v3', 'XA': 'extra',
         'SO': 'shootout'}
_LABELS = {'F': 'Forward lines', 'D': 'Defence pairs', 'G': 'Goalies', 'PP1': 'Power play 1', 'PP2': 'Power play 2',
           'PP4A': '4-man power play 1', 'PP4B': '4-man power play 2', 'PK1': 'Penalty kill 1', 'PK2': 'Penalty kill 2',
           'PK3': 'Penalty kill 3', 'PM1': '3-man penalty kill 1', 'PM2': '3-man penalty kill 2',
           'PM3': '3-man penalty kill 3', 'V41': '4 on 4, unit 1', 'V42': '4 on 4, unit 2', 'V43': '4 on 4, unit 3',
           'V31': '3 on 3, unit 1', 'V32': '3 on 3, unit 2', 'V33': '3 on 3, unit 3', 'XA': 'Extra attackers',
           'SO': 'Shootout'}


@dataclass(frozen=True)
class Unit:
    key: str
    tab: str
    label: str
    slots: tuple        # (label, position wanted or '')
    tags: tuple

    def layout(self):
        return {'key': self.key, 'tab': self.tab, 'label': self.label,
                'slots': [{'label': a, 'position': b} for a, b in self.slots]}


def _units():
    out = []
    for key, _label, names, tags in slotmap.MODES:
        tab = _TABS.get(key) or _TABS[key[:2]]
        key = {'EVF': 'F', 'EVD': 'D'}.get(key, key)
        if key == 'F':
            slots = [(f'Line {n[1]} {n[2:]}', n[2:]) for n in names]
        elif key == 'D':
            slots = [(f'Pair {n[1]} {n[2:]}', n[2:]) for n in names]
        elif key in ('XA', 'SO'):
            slots = [(('Attacker ' if key == 'XA' else 'Shooter ') + n, '') for n in names]
        else:
            slots = [(n, n) for n in names]
        out.append(Unit(key, tab, _LABELS[key], tuple(slots), tuple(tags)))
    out.insert(2, Unit('G', 'even', _LABELS['G'], (('Starter', 'G'), ('Backup', 'G')), tuple(slotmap.G_TAGS)))
    return tuple(out)


UNITS = _units()
BY_KEY = {u.key: u for u in UNITS}
SPECIAL = tuple(u.key for u in UNITS if u.key not in BASE)
TAGS = tuple(t for u in UNITS for t in u.tags)
# NHL Threes' own spots (NHL 19's names for them): no screen shows them, they follow the first line
THREES = {'wVhZ': ('F', 1), 'WLFw': ('F', 0), 'qxQe': ('D', 0), 'bxyH': ('G', 0), 'GobF': ('G', 1), 'tbJa': ('SO', 0),
          'oigE': ('SO', 1)}

# what a unit wants, for dealing: attributes of a skater's card
_OFFENCE = ('offensiveAwareness', 'passing', 'puckControl', 'deking', 'wristshotAccuracy', 'slapshotAccuracy')
_DEFENCE = ('defensiveAwareness', 'stickChecking', 'shotBlocking', 'poise', 'endurance')
_SPEED = ('speed', 'acceleration', 'puckControl', 'offensiveAwareness', 'defensiveAwareness')
_SHOOTOUT = ('deking', 'wristshotAccuracy', 'puckControl', 'poise', 'handeye')
WANTS = {'pp': _OFFENCE, 'pk': _DEFENCE, '4v4': _SPEED, '3v3': _SPEED, 'extra': _OFFENCE, 'shootout': _SHOOTOUT}


def editable(world, number):
    """Teams whose lines the game uses: the club leagues, and the national and classic teams."""
    lg = world.league(number)
    return bool(number > 0 and lg.playable and (lg.roster_rules or lg.lines_from_rows))


def slot_label(tag):
    for u in UNITS:
        if tag in u.tags:
            name = u.slots[u.tags.index(tag)][0]
            return name if u.key in ('F', 'D') else f'{u.label}: {name}'
    return 'a 3-on-3 spot'


def read(world, number):
    """({unit key: [player id or None]}, {tag: [rows]} of the spots not held exactly once) of a team."""
    held = {}
    for row in world.teams.get(number, ()):
        for tag in TAGS:
            if row[tag]:
                held.setdefault(tag, []).append(row)
    players = {id(row): w for w, row in world.members(number).items()}
    units = {u.key: [players.get(id(held[t][0])) if len(held.get(t, ())) == 1 else None for t in u.tags]
             for u in UNITS}
    return units, {t: held.get(t, []) for t in TAGS if len(held.get(t, ())) != 1}


def problems(world, number):
    """Sentences for what is wrong with a team's lines; [] when the game can use them."""
    if not editable(world, number):
        return []
    units, bad = read(world, number)
    out = []
    empty = [slot_label(t) for t, rows in bad.items() if not rows]
    twice = [slot_label(t) for t, rows in bad.items() if rows]
    lost = [slot_label(t) for u in UNITS for t, w in zip(u.tags, units[u.key]) if w is None and t not in bad]
    for words, names in (('held by nobody', empty + lost), ('held by two or more players', twice)):
        if names:
            more = f' and {len(names) - 3} more' if len(names) > 3 else ''
            out.append(f'Line spots {words}: {", ".join(names[:3])}{more}.')
    if not out:
        for key in BASE:
            for (label, _p), w in zip(BY_KEY[key].slots, units[key]):
                if (world.position(w) == 'G') != (key == 'G'):
                    out.append(f'{world.name(w)} ({world.position(w)}) is in the spot {label}.')
        double = [w for w, n in Counter(w for k in BASE for w in units[k]).items() if n > 1]
        if double:
            out.append('In two even-strength spots at once: ' + ', '.join(world.name(w) for w in double) + '.')
        dressed = {w for w, row in world.members(number).items() if row[DRESSED]}
        if dressed != {w for k in BASE for w in units[k]}:
            out.append('The dressed players are not the 20 on the lines.')
    return out


def write(world, number, units):
    """Give a team exactly these lines (every unit, no gaps allowed for what is None: that spot is held by nobody)."""
    members = world.members(number)
    for row in world.teams.get(number, ()):
        for tag in (*TAGS, *THREES, DRESSED):
            row[tag] = 0
    for u in UNITS:
        for tag, w in zip(u.tags, units[u.key]):
            if w is not None:
                members[w][tag] = 1
                if u.key in BASE:
                    members[w][DRESSED] = 1
    for tag, (key, i) in THREES.items():
        w = units[key][i]
        if w is not None:
            members[w][tag] = 1


# --- dealing ---------------------------------------------------------------------------------------
def skill(world, w, names):
    if world.rated[w][0] != 'dSvy':
        return 0
    return sum(world.rating(w, eaattr.SKATER[n]) for n in names) / len(names)


def _penalty(position, want):
    """What playing out of position costs in overall points; None: never (a goalie and a skater's spot)."""
    if (position == 'G') != (want == 'G'):
        return None
    if not want or position == want:
        return 0
    if group(position) != group(want):
        return 40
    return 8 if 'C' in (position, want) else 3


class Dealer:
    def __init__(self, world, number, out=()):
        self.world, self.number = world, number
        self.position = {w: world.position(w) for w in world.members(number) if w in world.rated}
        self.out = set(out)                                     # hurt: dressed only when nobody else is left
        self.overall = {w: world.overall(w) for w in self.position}
        self._skill = {}

    def best(self, pool, want, score):
        cost = {w: _penalty(self.position[w], want) for w in pool}
        return min((w for w in pool if cost[w] is not None),
                   key=lambda w: (w in self.out, cost[w] - score(w), w), default=None)

    def skill(self, tab):
        names = WANTS[tab]

        def score(w):
            k = (tab, w)
            if k not in self._skill:
                self._skill[k] = skill(self.world, w, names) * 0.6 + self.overall[w] * 0.4
            return self._skill[k]
        return score

    def base(self, units):
        """F, D and G of `units` with every gap, stranger and repeat replaced by the best player left."""
        used, out = set(), {}
        for key in BASE:
            keep = []
            for w in units.get(key) or [None] * len(BY_KEY[key].slots):
                ok = w in self.position and w not in used and (self.position[w] == 'G') == (key == 'G')
                keep.append(w if ok else None)
                if ok:
                    used.add(w)
            out[key] = keep
        for key in BASE:
            # centres first, or the best one ends up on the wing of line 1
            for i, (_label, want) in sorted(enumerate(BY_KEY[key].slots), key=lambda t: t[1][1] != 'C'):
                if out[key][i] is None:
                    w = self.best([p for p in self.position if p not in used], want, self.overall.get)
                    if w is not None:
                        out[key][i] = w
                        used.add(w)
        return out

    def special(self, units, base):
        """The other units, each from the dressed skaters: what `units` has and may stay, then the best for the unit."""
        dressed = [w for k in ('F', 'D') for w in base[k] if w is not None]
        out, taken = {}, {}
        for u in UNITS:
            if u.key in BASE:
                continue
            row = []
            for w in units.get(u.key) or [None] * len(u.slots):
                row.append(w if w in dressed and w not in row else None)
            score = self.skill(u.tab)
            before = taken.setdefault((u.tab, len(u.slots)), set())      # the first unit's players come last for the second
            for i, (_label, want) in enumerate(u.slots):
                if row[i] is None:
                    free = [w for w in dressed if w not in row]
                    row[i] = self.best([w for w in free if w not in before] or free, want, score)
            before.update(w for w in row if w is not None)
            out[u.key] = row
        return out

    def complete(self, units, heirs=None):
        """`units` with everything missing dealt. `heirs` {player gone: who takes his special-team spots}."""
        base = self.base(units)
        if heirs:
            units = {k: [heirs.get(w, w) for w in row] for k, row in units.items()}
        return {**base, **self.special(units, base)}


def heirs_of(old, new):
    """{player who no longer dresses: the one who took his even-strength spot}"""
    now = {w for k in BASE for w in new[k]}
    return {a: b for k in BASE for a, b in zip(old[k], new[k]) if a is not None and a not in now and b is not None}


def refill(world, number, out=()):
    """After players came or went: keep the lines, deal what is missing. Nothing for teams that have no lines."""
    if not editable(world, number) or world.league(number).lines_from_rows:
        return
    old, _bad = read(world, number)
    write(world, number, Dealer(world, number, out).complete(old))


def put(world, number, wanted):
    """Set the units in `wanted` ({key: [ids]}), keep the rest, as the Lines tab does. Raises EditError."""
    if not editable(world, number):
        raise EditError(f"The lines of {world.team_name(number)} can't be edited: the game does not use that team.")
    members = world.members(number)
    for key, ids in wanted.items():
        u = BY_KEY.get(key)
        if u is None:
            raise EditError(f'There is no line unit {key}.')
        if not isinstance(ids, (list, tuple)) or len(ids) != len(u.slots):
            raise EditError(f'{u.label} needs {len(u.slots)} players.')
        for (label, _p), w in zip(u.slots, ids):
            if w is None:
                raise EditError(f'{u.label}: pick a player for {label}.')
            if w not in members:
                raise EditError(f'{u.label}: {world.name(w) if w in world.at else w} is not on '
                                f'{world.team_name(number)}.')
            if (world.position(w) == 'G') != (key == 'G'):
                raise EditError(f'{u.label}: {world.name(w)} is a {"goalie" if key != "G" else "skater"}.')
        twice = [w for w, n in Counter(ids).items() if n > 1]
        if twice:
            raise EditError(f'{u.label}: {world.name(twice[0])} is picked twice.')
    old, bad = read(world, number)
    if any(t in bad for k in BASE if k not in wanted for t in BY_KEY[k].tags):
        raise EditError('The line spots of this team are mixed up. Use Repair lines first.')
    base = {k: list(wanted.get(k, old[k])) for k in BASE}
    twice = [w for w, n in Counter(w for k in BASE for w in base[k]).items() if n > 1]
    if twice:
        raise EditError(f'{world.name(twice[0])} is in two even-strength spots. Everybody dresses once.')
    dressed = {w for k in ('F', 'D') for w in base[k]}
    for key, ids in wanted.items():
        if key not in BASE:
            for w in ids:
                if w not in dressed:
                    raise EditError(f'{BY_KEY[key].label}: {world.name(w)} is not on a line, so he does not dress.')
    units = {**{k: old[k] for k in SPECIAL}, **{k: list(v) for k, v in wanted.items()}, **base}
    done = Dealer(world, number).complete(units, heirs_of(old, base))
    write(world, number, done)


def deal(world, number, keys=None, out=()):
    """The best lines a team can play: {unit key: [ids]} for `keys` (None: all). Changes nothing."""
    old, _bad = read(world, number)
    keys = [u.key for u in UNITS if keys is None or u.key in keys]
    units = {k: v for k, v in old.items() if k not in keys}
    done = Dealer(world, number, out).complete(units)
    if any(w is None for k in keys for w in done[k]):
        raise EditError(f'{world.team_name(number)} has too few players: it takes 18 skaters and 2 goalies.')
    return {k: done[k] for k in keys}
