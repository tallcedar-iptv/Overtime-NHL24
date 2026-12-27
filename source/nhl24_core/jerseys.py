"""The jersey lists of a roster. A save carries its own copy of the game's list of jerseys (xjgw) and of their colours and
parts (hHbv), so a roster saved before a mod package was installed does not offer the package's jerseys, and one saved with it
still lists them after the package is gone. `match` takes both lists from the installed game's own database. Nothing else is
taken: team names, ratings and lines stay the roster's.

A row of xjgw is one jersey of one team, known by its team and its style number. `leave_out` keeps jerseys that are new to the
roster out of it. It cannot keep out a home or away jersey, and what the roster already lists always follows the game: no entry
may point at pictures that are gone. hHbv is always taken whole.

`add` puts one jersey on a team's list, whatever team's it is, and `remove` takes one off again. They follow the rules of
Hockey Modding Suite's JerseySlots.Write (Sonku and its authors): a copied row, the next free number of the team, the table
sorted by team and number. A jersey's pictures are named by three columns: the art's number (kOtt's artid), make and look.
hHbv has the colours of the gear that goes with them, by team, art, make and look, each stored one higher, 0 for "any". The
game keeps it sorted by team and piece of gear and numbered from 0, and what is added goes there. `match` keeps the
jerseys it is told were added here (`keep`), and their gear colours."""
from . import codec
from .errors import EditError, SlotError
from .vendor.rostertool import leagues

LIST, COLOURS = 'xjgw', 'hHbv'
TABLES = (LIST, COLOURS)
TEAM, STYLE, KIND, ERA, FOLDER, ORDER = 'mCXg', 'tYnx', 'UuZg', 'cVLR', 'FccT', 'XMjH'
ART, LIGHT, DEFAULT, ACTIVE, FE_FOLDER, LEADER_FOLDER = 'GDQL', 'Ughr', 'yFSM', 'kKYN', 'ddOX', 'opkv'
C_TEAM, C_ART, C_ERA, C_FOLDER, C_PIECE, C_INDEX = 'dXSB', 'TtEM', 'VhbR', 'FccT', 'jJpM', 'vfEq'     # hHbv's columns
HOME, AWAY, THIRD, EXTRA = 0, 1, 2, 6     # KIND: 2 is a current alternate, 3 to 6 older or extra jerseys
ALWAYS = (HOME, AWAY)


def _rows(db, table):
    return [bytes(db[a:a + table.row_size]) for a in range(table.rows, table.rows + table.count * table.row_size, table.row_size)]


def read(game):
    """{table: (fields, row size, rows)} of the game database's bytes. EditError when they are not whole or not there."""
    try:
        tables = codec.tables(game)
        out = {tag: (tuple(tables[tag].fields), tables[tag].row_size, _rows(game, tables[tag])) for tag in TABLES}
    except (SlotError, KeyError, IndexError, ValueError) as err:
        raise EditError("The game's jersey list could not be read, so nothing was changed.") from err
    if not all(rows and len(rows[-1]) == size for _fields, size, rows in out.values()):
        raise EditError("The game's jersey list could not be read, so nothing was changed.")
    return out


def _decode(fields, rows):
    """[{team, style, kind, era, folder, order}] of xjgw rows, in order; None when a column is not there. `team` is the core's
    team number (docs/CORE24.md). With `art` (the number of the art) and `light` where the list has those columns."""
    at = {f[0]: (f[2], (1 << f[3]) - 1) for f in fields}
    want = {'team': TEAM, 'style': STYLE, 'kind': KIND, 'era': ERA, 'folder': FOLDER, 'order': ORDER}
    if not all(tag in at for tag in want.values()):
        return None
    want.update({name: tag for name, tag in (('art', ART), ('light', LIGHT)) if tag in at})
    out = []
    for row in rows:
        v = int.from_bytes(row, 'little')
        one = {name: v >> at[tag][0] & at[tag][1] for name, tag in want.items()}
        one['team'] += 1
        out.append(one)
    return out


def key(entry):
    return entry['team'], entry['style']


def look(entry):
    """What a jersey shows: (art, make, look)."""
    return entry.get('art'), entry['era'], entry['folder']


def entries(lists):
    """The jerseys of what `read` returned: [{team, style, kind, era, folder, order}]."""
    fields, _size, rows = lists[LIST]
    out = _decode(fields, rows)
    if out is None:
        raise EditError("The game's jersey list could not be read, so nothing was changed.")
    return out


def arts(game):
    """{team number: the number of its art} of the teams table of the game database's bytes; {} when it has no such column."""
    try:
        t = codec.tables(game)['kOtt']
        at = {f[0]: (f[2], (1 << f[3]) - 1) for f in t.fields}
        out = {}
        for i in range(t.count if 'lOnr' in at else 0):
            v = int.from_bytes(game[t.rows + i * t.row_size:t.rows + (i + 1) * t.row_size], 'little')
            n, art = (v >> at[tag][0] & at[tag][1] for tag in ('buDa', 'lOnr'))
            if n or not i:                      # an empty record says 0, as in `teams`
                out.setdefault(n + 1, art)
        return out
    except (SlotError, KeyError, IndexError, ValueError) as err:
        raise EditError("The game's list of teams could not be read.") from err


def teams(game):
    """{team number: (full name, League)} of the teams table of the game database's bytes."""
    try:
        t = codec.tables(game)['kOtt']
        at = {f[0]: (f[2], f[3]) for f in t.fields}
        (number, bits), (name, size) = at['buDa'], at['cXHn']
        out = {}
        for i in range(t.count):
            row = bytes(game[t.rows + i * t.row_size:t.rows + (i + 1) * t.row_size])
            n = int.from_bytes(row, 'little') >> number & (1 << bits) - 1
            if n == 0 and i:
                continue                        # an empty record says 0, as Anaheim does: only the first counts
            text = row[name // 8:(name + size) // 8].split(b'\0')[0].decode('utf-8', 'replace').strip()
            out.setdefault(n + 1, (text or f'Team {n + 1}', leagues.league_of(n + 1)))
    except (SlotError, KeyError, IndexError, ValueError) as err:
        raise EditError("The game's list of teams could not be read.") from err
    return out


def compare(mine, game, own=()):
    """What `match` would do, as {'new', 'gone', 'changed': [(team, style)]}. Both are what `read` returned. `own`: the
    (team, style) the player added, which count for nothing here."""
    a = {key(e): row for e, row in zip(entries(mine), mine[LIST][2]) if key(e) not in own}
    b = {key(e): row for e, row in zip(entries(game), game[LIST][2])}
    return {'new': [k for k in b if k not in a], 'gone': [k for k in a if k not in b],
            'changed': [k for k in b if k in a and a[k] != b[k]]}


def _both(jerseys):
    """The teams that have a home and an away jersey."""
    home, away = ({e['team'] for e in jerseys if e['kind'] == kind} for kind in ALWAYS)
    return home & away


def _selected(fields, rows, had, leave_out):
    """The game's rows without the left out ones that the roster (`had`: its jerseys) does not have."""
    jerseys = _decode(fields, rows)
    if jerseys is None or had is None:
        if leave_out:
            raise EditError("The game's jersey list could not be read, so nothing was changed.")
        return rows
    skip = {tuple(k) for k in leave_out} - {key(e) for e in had}
    kept = [(row, e) for row, e in zip(rows, jerseys) if key(e) not in skip or e['kind'] in ALWAYS]
    if _both(had) - _both([e for _row, e in kept]):
        raise EditError("In the game's list a team has lost its home or away jersey, so nothing was changed.")
    return [row for row, _e in kept]


class _Table:
    """Rows of one table as numbers, whose columns can be read and set."""

    def __init__(self, fields, size, rows):
        self.at, self.size = {f[0]: (f[2], (1 << f[3]) - 1) for f in fields}, size
        self.rows = [int.from_bytes(row, 'little') for row in rows]

    def get(self, row, tag):
        off, top = self.at[tag]
        return row >> off & top

    def top(self, tag):
        return self.at[tag][1]

    def put(self, row, **values):
        for tag, value in values.items():
            if tag in self.at:
                off, top = self.at[tag]
                if not 0 <= value <= top:
                    raise EditError('That jersey has a number the list cannot hold, so nothing was changed.')
                row = row & ~(top << off) | value << off
        return row

    def out(self):
        return [row.to_bytes(self.size, 'little') for row in self.rows]


def _gear(colours, team, art, era=None, folder=None):
    """The places of hHbv's rows for a team's art: all of them, or those that count for one make and look."""
    if not all(tag in colours.at for tag in (C_TEAM, C_ART, C_ERA, C_FOLDER)):
        return []
    return [i for i, row in enumerate(colours.rows) if colours.get(row, C_TEAM) == team and colours.get(row, C_ART) == art + 1
            and (era is None or colours.get(row, C_ERA) in (0, era + 1) and colours.get(row, C_FOLDER) in (0, folder + 1))]


def _numbered(colours):
    return C_INDEX in colours.at and all(colours.get(row, C_INDEX) == i for i, row in enumerate(colours.rows))


def own_colours_off(mine, game):
    """hHbv's rows of `mine` without those `add` brought: the ones for art that the game has no rows of on that team."""
    colours, theirs = _Table(*mine[COLOURS]), _Table(*game[COLOURS])
    if not all(tag in table.at for tag in (C_TEAM, C_ART) for table in (colours, theirs)):
        return mine[COLOURS][2]
    pairs = {(theirs.get(row, C_TEAM), theirs.get(row, C_ART)) for row in theirs.rows}
    rows = [row for row in colours.rows if (colours.get(row, C_TEAM), colours.get(row, C_ART)) in pairs]
    if len(rows) == len(colours.rows):
        return mine[COLOURS][2]
    colours.rows = [colours.put(row, **{C_INDEX: i}) for i, row in enumerate(rows)] if _numbered(colours) else rows
    return colours.out()


def _put_gear(colours, team, rows):
    """Rows of hHbv to the team's own, without those it has: each after the ones for the same piece of gear, as the game sorts
    them. The rows that are there keep their order, also where a mod package has put them in another one."""
    if not rows:
        return
    numbered = _numbered(colours)
    rows = [colours.put(row, **{C_TEAM: team, C_INDEX: 0}) for row in rows]
    had = {colours.put(row, **{C_INDEX: 0}) for row in colours.rows if colours.get(row, C_TEAM) == team}
    rows = [row for row in dict.fromkeys(rows) if row not in had]
    pieces = C_PIECE in colours.at
    for row in rows:
        piece = colours.get(row, C_PIECE) if pieces else 0
        there = [(colours.get(r, C_PIECE) if pieces else 0, i) for i, r in enumerate(colours.rows) if colours.get(r, C_TEAM) == team]
        before = [one for one in there if one[0] <= piece]
        at = (max(before)[1] + 1 if before else min(i for _p, i in there) if there
              else sum(colours.get(r, C_TEAM) < team for r in colours.rows))
        colours.rows.insert(at, row)
    if rows and numbered:
        colours.rows = [colours.put(row, **{C_INDEX: i}) for i, row in enumerate(colours.rows)]


def _put_jersey(jerseys, row):
    """A row into xjgw, which stays sorted by team and number."""
    jerseys.rows.append(row)
    jerseys.rows.sort(key=lambda r: (jerseys.get(r, TEAM), jerseys.get(r, STYLE)))


def _next(jerseys, others, team, tag):
    """The team's next free number in a column, past those of `others` (the game's list) too."""
    used = [t.get(row, tag) for t in (jerseys, others) if t for row in t.rows if t.get(row, TEAM) == team - 1]
    return max(used, default=-1) + 1


def _open(world):
    """The roster's two tables: ({tag: _Table}, {tag: room})."""
    mine = codec.tables(world.db)
    if not all(tag in mine for tag in TABLES):
        raise EditError("This roster's jersey list could not be read, so nothing was changed.")
    out = {tag: _Table(mine[tag].fields, mine[tag].row_size, _rows(world.db, mine[tag])) for tag in TABLES}
    if not all(tag in out[LIST].at for tag in (TEAM, STYLE, KIND, ERA, FOLDER, ORDER, ART)):
        raise EditError("This roster's jersey list is not laid out as expected, so nothing was changed.")
    return out, {tag: mine[tag].capacity for tag in TABLES}


def _room(tables, room):
    for tag, what in ((LIST, 'jerseys'), (COLOURS, 'gear colours')):
        if len(tables[tag].rows) > room[tag]:
            raise EditError(f"This roster's list of {what} is full ({room[tag]:,}), so nothing was changed. Remove a jersey you "
                            'added first.')


def add(world, team, art, era, folder, kind=THIRD, light=None, source=None, game=None, name=''):
    """Put the jersey with these pictures on a team's list, as one more jersey after its others. `source`: the team whose
    jersey it is; its gear colours are copied. `game`: the installed game's lists (`read`), where the row and the colours come
    from when the roster has none of them. `light`: a light jersey; None: as its row says, else no. `name`: the team's."""
    tables, room = _open(world)
    mine, name = tables[LIST], name or 'This team'
    theirs = _Table(*game[LIST]) if game and tuple(f[0] for f in game[LIST][0]) == tuple(mine.at) else None
    own = sorted((row for row in mine.rows if mine.get(row, TEAM) == team - 1), key=lambda r: (mine.get(r, ORDER), mine.get(r, STYLE)))
    if not own:
        raise EditError(f'{name} has no jerseys in this roster, so none can be added to it.')

    def shows(row):
        return (mine.get(row, ART), mine.get(row, ERA), mine.get(row, FOLDER)) == (art, era, folder)
    if any(map(shows, own)):
        raise EditError(f'{name} already has this jersey.')
    number, order = _next(mine, theirs, team, STYLE), _next(mine, None, team, ORDER)
    if number > mine.top(STYLE) or order > mine.top(ORDER):
        raise EditError(f'{name} has no room for another jersey, so nothing was changed.')
    same = [row for row in mine.rows + (theirs.rows if theirs else []) if shows(row)]
    same.sort(key=lambda row: mine.get(row, TEAM) != (source or 0) - 1)
    row = same[0] if same else own[0]
    if light is None:
        light = bool(same) and LIGHT in mine.at and mine.get(row, LIGHT)
    _put_jersey(mine, mine.put(row, **{TEAM: team - 1, STYLE: number, ACTIVE: 1, ORDER: order, ART: art, ERA: era, FOLDER: folder,
                                       FE_FOLDER: folder, LEADER_FOLDER: folder, KIND: kind, DEFAULT: 0, LIGHT: int(bool(light))}))
    colours = tables[COLOURS]
    if source and source != team:
        for table in (colours, _Table(*game[COLOURS]) if game and tuple(f[0] for f in game[COLOURS][0]) == tuple(colours.at) else None):
            found = _gear(table, source, art, era, folder) if table else []
            if found:
                _put_gear(colours, team, [table.rows[i] for i in found])
                break
    _room(tables, room)
    for tag in TABLES:
        world._rewrite(tag, tables[tag].out())
    return f'{name}: a jersey added.', [f'Jersey list: {len(mine.rows) - 1:,} -> {len(mine.rows):,} entries'], []


def remove(world, team, style, art=None, name=''):
    """Take one jersey off a team's list. `art`: the team's own art; the gear colours of any other go when its last jersey does."""
    tables, _room_ = _open(world)
    mine, name = tables[LIST], name or 'This team'
    gone = [row for row in mine.rows if (mine.get(row, TEAM), mine.get(row, STYLE)) == (team - 1, style)]
    if not gone:
        raise EditError(f'{name} does not have that jersey any more.')
    mine.rows = [row for row in mine.rows if row not in gone]
    left = [row for row in mine.rows if mine.get(row, TEAM) == team - 1]
    if {mine.get(row, KIND) for row in gone} & set(ALWAYS) - {mine.get(row, KIND) for row in left}:
        raise EditError(f'{name} would be without a home or away jersey, so nothing was changed.')
    its, colours = mine.get(gone[0], ART), tables[COLOURS]
    if art is not None and its != art and all(mine.get(row, ART) != its for row in left):
        numbered, drop = _numbered(colours), set(_gear(colours, team, its))
        colours.rows = [row for i, row in enumerate(colours.rows) if i not in drop]
        if numbered:
            colours.rows = [colours.put(row, **{C_INDEX: i}) for i, row in enumerate(colours.rows)]
    for tag in TABLES:
        world._rewrite(tag, tables[tag].out())
    return f'{name}: a jersey removed.', [f'Jersey list: {len(mine.rows) + 1:,} -> {len(mine.rows):,} entries'], []


def _with_kept(world, new, keep):
    """The rows of both tables from the game's (`new`) with the roster's own jerseys `keep` put in again. One whose number the
    game now uses gets the team's next; one the game now lists itself is left to it."""
    old, _room_ = _open(world)
    mine, tables = old[LIST], {tag: _Table(*new[tag]) for tag in TABLES}
    jerseys = tables[LIST]
    have = {tuple(jerseys.get(row, tag) for tag in (TEAM, ART, ERA, FOLDER)) for row in jerseys.rows}
    for row in mine.rows:
        team = mine.get(row, TEAM) + 1
        if (team, mine.get(row, STYLE)) not in keep or tuple(mine.get(row, tag) for tag in (TEAM, ART, ERA, FOLDER)) in have:
            continue
        if any((jerseys.get(r, TEAM) + 1, jerseys.get(r, STYLE)) == (team, mine.get(row, STYLE)) for r in jerseys.rows):
            number = _next(jerseys, mine, team, STYLE)
            if number > mine.top(STYLE):
                raise EditError('A team has no room for the jerseys you added to it, so nothing was changed.')
            row = mine.put(row, **{STYLE: number})
        _put_jersey(jerseys, row)
        art = mine.get(row, ART)
        if not _gear(tables[COLOURS], team, art):
            _put_gear(tables[COLOURS], team, [old[COLOURS].rows[i] for i in _gear(old[COLOURS], team, art)])
    return {tag: (*new[tag][:2], tables[tag].out()) for tag in TABLES}


def match(world, game, leave_out=(), keep=()):
    """Give the roster the game's jersey lists: `game` is the game database's bytes, or what `read` made of them.
    `leave_out`: the (team, style) of new jerseys that stay out; `keep`: those of the roster's own that the game does not list
    and that stay. Returns (message, changes, player ids), as Roster._edit wants."""
    new, mine = dict(game) if isinstance(game, dict) else read(game), codec.tables(world.db)
    had = 0
    for tag, (fields, size, rows) in new.items():
        table = mine.get(tag)
        if table is None or tuple(table.fields) != fields or table.row_size != size:
            raise EditError("This roster's jersey list is not laid out like the game's, so nothing was changed.")
        if tag == LIST:
            had, before, whole = table.count, _decode(fields, _rows(world.db, table)), len(rows)
            own = {tuple(k) for k in keep}                  # their numbers are not those of the game's jerseys
            rows = _selected(fields, rows, before and [e for e in before if key(e) not in own], leave_out)
            new[tag] = (fields, size, rows)
            left = whole - len(rows)
    if keep:
        new = _with_kept(world, new, own)
    for tag, (_fields, _size, rows) in new.items():
        table = mine[tag]
        if len(rows) > table.capacity:
            raise EditError(f'This roster has room for {table.capacity:,} jersey entries and it would need {len(rows):,}'
                            f'{" without the ones left out" if tag == LIST and left else ""}, so nothing was changed.')
    now = len(new[LIST][2])
    if all(_rows(world.db, mine[tag]) == rows for tag, (_f, _s, rows) in new.items()):
        return ('Nothing to add: this roster already has these jerseys.' if left
                else 'This roster already has the same jerseys as the game.'), [], []
    for tag, (_fields, _size, rows) in new.items():
        world._rewrite(tag, rows)
    if left:
        old, kept = {key(e) for e in before}, {key(e) for e in _decode(new[LIST][0], new[LIST][2])}
        added, gone = len(kept - old), len(old - kept)
        said = [f'{added:,} {"jersey" if added == 1 else "jerseys"} added'] if added else []
        said += [f'{gone:,} that the game no longer has taken out'] if gone else []
        return (f'{", ".join(said) or "The jerseys follow the game again"}. {left:,} of the game\'s jerseys left out.',
                [f'Jersey list: {had:,} -> {now:,} entries'], [])
    if now == had:
        return 'The jerseys now match the game.', [f'Jersey list: {now:,} entries, some of them changed'], []
    what = f'{abs(now - had):,} more' if now > had else f'{abs(now - had):,} fewer'
    return (f'The jerseys now match the game: {what} jersey {"entry" if abs(now - had) == 1 else "entries"}.',
            [f'Jersey list: {had:,} -> {now:,} entries'], [])
