"""A team's strategies in NHL 24. The evidence behind every field here is in docs/STRATEGY24.md.

    EeYo   one row per team, key `vfEq` = team number - 1 (0-31 the NHL)
    IEZE   the custom teams, same fields

Ported from Overtime's strategy.py (MIT, MatusRiedl): 36 of its 40 fields are in NHL 24 under the same tag with the same
meaning. NHL 24 has no single Power Play and Penalty Kill choice any more; it has sets of fields per special-teams unit.
Which is which is not known, so none of them is offered.

A field's range is the game's own (the words it has, or the slider's ends), never wider than its bits in this save.
"""
from dataclasses import dataclass

TABLES = ('EeYo', 'IEZE')
KEY = 'vfEq'

OFFENCE = ('Overload', 'Crash the Net', 'Behind the Net')
PRESSURE = ('Defend Lead', 'Conservative', 'Standard', 'Aggressive', 'Full Attack')
SLIDER = 10             # 0-10, 5 in the middle
NO_WORDS = 'The roster uses this setting, but the game has no name for it on its own screen.'
SAME = 'Every team has the same value here, in NHL 19 too, so only the field\'s name says what it is.'
NOT_COMPARED = "The words are in the order of the game's own list; they were not compared with its screen."


@dataclass(frozen=True)
class Field:
    field: str
    label: str
    tags: tuple
    options: tuple = ()
    words: tuple = ()
    high: int = 0
    confidence: str = 'proven'
    note: str = ''

    @property
    def top(self):
        return len(self.options) - 1 if self.options else self.high

    def layout(self):
        d = {'field': self.field, 'label': self.label, 'kind': 'choice' if self.options else 'slider', 'low': 0,
             'high': self.top, 'confidence': self.confidence, 'note': self.note}
        return {**d, 'options': list(self.options)} if self.options else {**d, 'words': list(self.words)}


def _tags(tag):
    return (tag,) if isinstance(tag, str) else tag


def _choice(field, label, tag, options, **kw):
    return Field(field, label, _tags(tag), options=options, **kw)


def _slider(field, label, tag, left, right, high=SLIDER, **kw):
    return Field(field, label, _tags(tag), words=(left, right), high=high, **kw)


_OFFENCE_TAGS = ('eRIF', 'LIlj', 'ALBZ', 'CPwO')
# a forward line's bias 1 to 5, a defence pair's bias 1 and 2
_FORWARD_TAGS = (('CaPK', 'TTSs', 'IYiC', 'GcXB', 'Jfbj'), ('TypP', 'OHMx', 'NMIj', 'rARc', 'YDBq'),
                 ('RNez', 'QUDF', 'PPzP', 'BbGY', 'KYqG'), ('cCAZ', 'ZLFn', 'CQJx', 'kgEy', 'fjUw'))
_DEFENCE_TAGS = (('KhBQ', 'LocO'), ('bFXp', 'GwSz'), ('ZWQF', 'IPNb'))


def _forward(n):
    b1, b2, b3, b4, b5 = _FORWARD_TAGS[n - 1]
    return (f'Forward Line {n}', (
        _choice(f'offense{n}', f'Line {n} Offence', _OFFENCE_TAGS[n - 1], OFFENCE),
        _slider(f'forward{n}_bias1', 'Carry or Dump', b1, 'Carry', 'Dump'),
        _slider(f'forward{n}_bias3', 'Cycle or Shoot', b3, 'Cycle', 'Shoot', confidence='likely', note=SAME),
        _slider(f'forward{n}_bias4', 'Efficiency or Energy', b4, 'Efficiency', 'Energy'),
        _slider(f'forward{n}_bias5', "Don't Block or Block", b5, "Don't Block", 'Block'),
        _slider(f'forward{n}_bias2', f'Line {n} tendency 2', b2, 'Low', 'High', confidence='likely', note=NO_WORDS)))


def _pair(n):
    b1, b2 = _DEFENCE_TAGS[n - 1]
    return (f'Defence Pair {n}', (
        _slider(f'defense{n}_bias1', 'Hold Line or Pinch', b1, 'Hold Line', 'Pinch'),
        _slider(f'defense{n}_bias2', 'Cycle or Shoot', b2, 'Cycle', 'Shoot')))


SECTIONS = (
    ('Team', (
        _choice('oz_forecheck', 'Forecheck', 'RBGh', ('1-2-2 Passive', '2-3', 'Weak Side Lock', '1-2-2 Aggressive')),
        _choice('nz_forecheck', 'Neutral Zone', 'uAeC', ('1-3-1', '1-4', '1-2-2 Red', '1-2-2 Blue')),
        _slider('trap_forecheck_bias', 'Trap or Forecheck', 'asrd', 'NZ', 'FC', high=6, confidence='likely', note=SAME),
        _choice('opressure', 'Offensive Pressure', 'TTVS', PRESSURE),
        _choice('dpressure', 'Defensive Pressure', 'xKvv',
                ('Protect Net', 'Contain Puck', 'Normal', 'Puck Side Attack', 'High Pressure')),
        _choice('defense', 'Defensive Strategy', 'rKer', ('Staggered', 'Tight Point', 'Collapsing'), confidence='likely',
                note="NHL 24 numbers these three differently from NHL 19. The order is worked out from the NHL teams' "
                     "values, not read from the game's screen."),
        _choice('breakout_control', 'Control Breakout', 'bMye', ('Strong Side Slant', 'Blue to Blue', 'Three High'),
                confidence='likely', note=NOT_COMPARED),
        _choice('breakout_quick', 'Quick Breakout', 'YpMo', ('Close Support', 'Stay Wide', 'Leave Zone Early'),
                confidence='likely', note=NOT_COMPARED))),
    *(_forward(n) for n in range(1, 5)), *(_pair(n) for n in range(1, 4)))
FIELDS = {f.field: f for _title, fields in SECTIONS for f in fields}


def layout():
    return [{'title': title, 'fields': [f.layout() for f in fields]} for title, fields in SECTIONS]


class Strategies:
    """The strategy rows of an open database (a rostermod.DB)."""

    def __init__(self, d):
        self.d = d
        self.tabs = [(d.tabs[t], {f[0]: f for f in d.tabs[t].fields}) for t in TABLES if t in d.tabs]

    def locate(self, number):
        """(table, its fields, row) of a team number, or None."""
        for t, fields in self.tabs:
            for row in range(t.n):
                if self.d.get(t, fields, row, KEY) == number - 1:
                    return t, fields, row
        return None

    def read(self, number):
        """({field: value or None}, {field: [values]} of the groups whose units differ), or None without a row."""
        at = self.locate(number)
        if at is None:
            return None
        t, fields, row = at
        values, mixed = {}, {}
        for f in FIELDS.values():
            got = [self.d.get(t, fields, row, tag) for tag in f.tags]
            same = len(set(got)) == 1
            values[f.field] = got[0] if same else None
            if not same:
                mixed[f.field] = got
        return values, mixed

    def write(self, number, values):
        t, fields, row = self.locate(number)
        for name, value in values.items():
            for tag in FIELDS[name].tags:
                self.d.put(t, fields, row, tag, value)

    def out_of_range(self):
        """[(team number, label, value, top)] of shown values past their range."""
        out = []
        for t, fields in self.tabs:
            for row in range(t.n):
                for f in FIELDS.values():
                    for tag in f.tags:
                        v = self.d.get(t, fields, row, tag)
                        if v > f.top:
                            out.append((self.d.get(t, fields, row, KEY) + 1, f.label, v, f.top))
        return out


def clean(values):
    """(the values that may be written, sentences for those that may not)"""
    ok, bad = {}, []
    for name, value in values.items():
        f = FIELDS.get(name)
        if f is None:
            bad.append(f'the Strategy tab has no {name}')
        elif not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= f.top:
            bad.append(f"{f.label}: {value!r} is not one of the game's values (0 to {f.top})")
        else:
            ok[name] = value
    return ok, bad


def word(f, value):
    """A value as the user reads it."""
    if f.options and value < len(f.options):
        return f.options[value]
    return str(value)
