"""Reading the colours of gloves and helmet of one outfit (writing them: suite_gearcolours.py). Nothing here writes, so
the AI helpers may load it.

The pictures of gloves and helmets are shared by all teams. The game colours them through their `_recolor` masks with the
zones of the table stockteamequipmenttable (hHbv): one row per team, piece, make, look and glove model, each column stored
one higher, 0 for "any". Piece 5 is the skater gloves (zones 1 to 12 show on the masks), piece 8 the helmet (zones 1 to
3). A row made for one make and look counts before an "any" row.
"""
from nhl24_core import codec, jerseys

from .suite_common import SuiteError
from .suite_jersey3d import MAKES

LOOKS = ('home away two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen '
         'eighteen nineteen').split() + [ten + one for ten in ('twenty', 'thirty')
                                         for one in ('', *'one two three four five six seven eight nine'.split())]
TABLE = 'hHbv'
ZONES = tuple('Sgir zZLN MSPH OeCM RdSS wkXk Pnby HwCn IzSx aoBK prFY kygm rxws ZVln qOph'.split())      # zone1..zone15
VARIANT = 'TKWL'                          # 0 any; a few teams have a second row for one glove model
PIECES = {'gloves': 5, 'helmet': 8}
# part -> the zones it paints. The first is the one read back.
PARTS = {'gloves': {'main': (10, 1, 2, 3, 8, 9, 11, 12, 13, 14, 15), 'second': (6, 5), 'trim': (4,), 'lettering': (7,)},
         'helmet': {'shell': (1,), 'second': (2,), 'lettering': (3,)}}

MSG_OUTFIT = 'This team has no such outfit, so nothing was changed.'
MSG_TABLE = "The game's list of gear colours is not laid out as expected, so nothing was changed."


# --- the table --------------------------------------------------------------------------------------------------------
class _Gear:
    """hHbv of one database's bytes."""

    def __init__(self, db):
        try:
            self.table = codec.tables(db)[TABLE]
            self.rows = jerseys._Table(self.table.fields, self.table.row_size, jerseys._rows(db, self.table))
        except Exception as err:  # noqa: BLE001
            raise SuiteError(MSG_TABLE, 'gear_table') from err
        need = (jerseys.C_TEAM, jerseys.C_ART, jerseys.C_ERA, jerseys.C_FOLDER, jerseys.C_PIECE, jerseys.C_INDEX,
                VARIANT, *ZONES)
        self.mark = 1 << (self.table.row_size * 8 - 1)
        if not all(tag in self.rows.at for tag in need) or any(f[2] + f[3] >= self.table.row_size * 8
                                                              for f in self.table.fields):
            raise SuiteError(MSG_TABLE, 'gear_table')

    def fits(self, team, piece, art, era, folder):
        """The places of the rows that count for this outfit."""
        get = self.rows.get
        return [i for i, row in enumerate(self.rows.rows)
                if get(row, jerseys.C_TEAM) == team and get(row, jerseys.C_PIECE) == piece
                and get(row, jerseys.C_ART) == art + 1 and get(row, jerseys.C_ERA) in (0, era + 1)
                and get(row, jerseys.C_FOLDER) in (0, folder + 1)]

    def best(self, places, variant):
        """The row the game is taken to use: its own make and look, then the look alone, then the make, then "any". An
        outfit that has only one glove model's row is read from that one."""
        get = self.rows.get
        mine = [i for i in places if get(self.rows.rows[i], VARIANT) == variant] or (places if not variant else [])
        return max(mine, key=lambda i: (2 * bool(get(self.rows.rows[i], jerseys.C_FOLDER))
                                        + bool(get(self.rows.rows[i], jerseys.C_ERA)), -i), default=None)


def is_added(row, row_size):
    """Whether this row of hHbv (as a number) is one that was added here."""
    return bool(row >> (row_size * 8 - 1) & 1)


def outfit_art(db, team, make, look):
    """The art number of a team's outfit, by the database's own jersey list. `make`, `look`: as the folders are called."""
    if make not in MAKES or look not in LOOKS:
        raise SuiteError(MSG_OUTFIT, 'outfit')
    for entry in jerseys.entries(jerseys.read(db)):
        if (entry['team'], entry['era'], entry['folder']) == (team, MAKES.index(make), LOOKS.index(look)) and 'art' in entry:
            return entry['art']
    raise SuiteError(MSG_OUTFIT, 'outfit')


def read_db(db, team, make, look, *, art=None):
    """{'team', 'make', 'look', 'gloves': {part: '#RRGGBB'}, 'helmet': {...}} of one outfit; a piece without a row is {}."""
    art = outfit_art(db, team, make, look) if art is None else art
    gear, out = _Gear(db), {'team': team, 'make': make, 'look': look}
    for what, piece in PIECES.items():
        places = gear.fits(team, piece, art, MAKES.index(make), LOOKS.index(look))
        at = gear.best(places, 0)
        out[what] = {} if at is None else {part: f'#{gear.rows.get(gear.rows.rows[at], ZONES[zones[0] - 1]):06X}'
                                           for part, zones in PARTS[what].items()}
    return out
