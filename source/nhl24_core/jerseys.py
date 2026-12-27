"""The jersey lists of a roster. A save carries its own copy of the game's list of jerseys (xjgw) and of their colours and
parts (hHbv), so a roster saved before a mod package was installed does not offer the package's jerseys, and one saved with it
still lists them after the package is gone. `match` takes both lists from the installed game's own database. Nothing else is
taken: team names, ratings and lines stay the roster's.

A row of xjgw is one jersey of one team, known by its team and its style number. `leave_out` keeps jerseys that are new to the
roster out of it. It cannot keep out a home or away jersey, and what the roster already lists always follows the game: no entry
may point at pictures that are gone. How hHbv belongs to single jerseys is only partly known, so it is always taken whole."""
from . import codec
from .errors import EditError, SlotError
from .vendor.rostertool import leagues

LIST, COLOURS = 'xjgw', 'hHbv'
TABLES = (LIST, COLOURS)
TEAM, STYLE, KIND, ERA, FOLDER, ORDER = 'mCXg', 'tYnx', 'UuZg', 'cVLR', 'FccT', 'XMjH'
HOME, AWAY = 0, 1               # KIND: 2 is a current alternate, 3 to 6 older or extra jerseys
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
    team number (docs/CORE24.md)."""
    at = {f[0]: (f[2], (1 << f[3]) - 1) for f in fields}
    want = {'team': TEAM, 'style': STYLE, 'kind': KIND, 'era': ERA, 'folder': FOLDER, 'order': ORDER}
    if not all(tag in at for tag in want.values()):
        return None
    out = []
    for row in rows:
        v = int.from_bytes(row, 'little')
        one = {name: v >> at[tag][0] & at[tag][1] for name, tag in want.items()}
        one['team'] += 1
        out.append(one)
    return out


def key(entry):
    return entry['team'], entry['style']


def entries(lists):
    """The jerseys of what `read` returned: [{team, style, kind, era, folder, order}]."""
    fields, _size, rows = lists[LIST]
    out = _decode(fields, rows)
    if out is None:
        raise EditError("The game's jersey list could not be read, so nothing was changed.")
    return out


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


def compare(mine, game):
    """What `match` would do, as {'new', 'gone', 'changed': [(team, style)]}. Both are what `read` returned."""
    a = {key(e): row for e, row in zip(entries(mine), mine[LIST][2])}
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


def match(world, game, leave_out=()):
    """Give the roster the game's jersey lists: `game` is the game database's bytes, or what `read` made of them.
    `leave_out`: the (team, style) of new jerseys that stay out. Returns (message, changes, player ids), as Roster._edit
    wants."""
    new, mine = dict(game) if isinstance(game, dict) else read(game), codec.tables(world.db)
    had = 0
    for tag, (fields, size, rows) in new.items():
        table = mine.get(tag)
        if table is None or tuple(table.fields) != fields or table.row_size != size:
            raise EditError("This roster's jersey list is not laid out like the game's, so nothing was changed.")
        if tag == LIST:
            had, before, whole = table.count, _decode(fields, _rows(world.db, table)), len(rows)
            rows = _selected(fields, rows, before, leave_out)
            new[tag] = (fields, size, rows)
        if len(rows) > table.capacity:
            raise EditError(f'This roster has room for {table.capacity:,} jersey entries and the game has {len(rows):,}'
                            f'{" without the ones left out" if tag == LIST and len(rows) < whole else ""}, so nothing was changed.')
    now = len(new[LIST][2])
    left = whole - now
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
