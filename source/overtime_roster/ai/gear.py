"""The one helper action for the gloves and helmet colours of an outfit (app/suite_gearread.py). It reads only: a helper
proposes colours in words, and the player puts them in."""
from nhl24_core import codec, jerseys

from ..app import suite_gearread, suite_t3db
from ..app.suite_common import SuiteError
from ..app.suite_gearread import LOOKS, MAKES
from . import actions, design

NAMES = {'black': 0x101010, 'dark grey': 0x404040, 'grey': 0x909090, 'white': 0xF0F0F0, 'cream': 0xE8E0C8,
         'red': 0xC01020, 'maroon': 0x6B141A, 'orange': 0xE85810, 'gold': 0xF0B020, 'old gold': 0xB09860,
         'yellow': 0xF8E020, 'green': 0x107040, 'dark green': 0x0C3828, 'teal': 0x007080, 'light blue': 0x60A8E0,
         'blue': 0x0A48A8, 'navy': 0x102048, 'purple': 0x502878, 'brown': 0x502818}
WHAT = {'main': 'main', 'second': 'cuff', 'trim': 'trim', 'lettering': 'lettering', 'shell': 'shell'}


def _parts(value):
    return value >> 16 & 255, value >> 8 & 255, value & 255


def near(colour):
    """The plain name closest to '#RRGGBB'."""
    mine = _parts(int(colour[1:], 16))
    return min(NAMES, key=lambda n: sum((a - b) ** 2 for a, b in zip(mine, _parts(NAMES[n]))))


def _team(teams, asked):
    asked = str(asked).strip().lower()
    hits = [n for n, (name, _l) in teams.items() if asked in (name.lower(), str(n))]
    hits = hits or sorted(n for n, (name, _l) in teams.items() if asked and asked in name.lower())
    if not hits:
        raise actions.ActionError('No team of the game has that name.')
    return hits[0]                      # the lowest number: an NHL team before its alumni


def gear_colours(bridge, team, make='adidas', look='home'):
    root, _version, index, _rows = design._game(bridge)
    try:
        db = suite_t3db.read_game_db(root, index, 'nhl_game')
        teams = jerseys.teams(db)
        number = _team(teams, team)
        found = suite_gearread.read_db(db, number, make, look)
    except (SuiteError, codec.SlotError) as err:
        raise actions.ActionError(str(err)) from None
    out = {'team': teams[number][0], 'make': make, 'look': look}
    said = []
    for what in suite_gearread.PIECES:
        out[what] = {part: {'colour': value, 'near': near(value)} for part, value in found[what].items()}
        word = 'glove' if what == 'gloves' else what
        said += [f"{word} {WHAT[part]} {v['near']} ({v['colour']})" for part, v in out[what].items()
                 if part in ('main', 'second', 'shell')]
    out['propose'] = (f"{out['team']}, {make} {look}: {', '.join(said)}. Tell me the colours you want instead, then press "
                      'the button in Overtime yourself: I cannot put them in.')
    return out


ACTIONS = (
    actions.Action('gear_colours', 'The colours of gloves and helmet of one outfit of one team, by part, each with the '
                   'closest plain name, and words to propose to the player. Reads only: no helper can put colours in.',
                   actions._schema({'team': {'type': 'string', 'maxLength': 60},
                                    'make': {'type': 'string', 'enum': list(MAKES)},
                                    'look': {'type': 'string', 'enum': list(LOOKS)}}, ('team',)), gear_colours),
)
