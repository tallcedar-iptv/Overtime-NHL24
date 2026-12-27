"""The jersey lists of a roster. A save carries its own copy of the game's list of jerseys (xjgw) and of their colours and
parts (hHbv), so a roster saved before a mod package was installed does not offer the package's jerseys, and one saved with it
still lists them after the package is gone. `match` takes both lists from the installed game's own database. Nothing else is
taken: team names, ratings and lines stay the roster's."""
from . import codec
from .errors import EditError, SlotError

LIST, COLOURS = 'xjgw', 'hHbv'
TABLES = (LIST, COLOURS)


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


def match(world, game):
    """Give the roster the game's jersey lists. Returns (message, changes, player ids), as Roster._edit wants."""
    new, mine = read(game), codec.tables(world.db)
    had = 0
    for tag, (fields, size, rows) in new.items():
        table = mine.get(tag)
        if table is None or tuple(table.fields) != fields or table.row_size != size:
            raise EditError("This roster's jersey list is not laid out like the game's, so nothing was changed.")
        if len(rows) > table.capacity:
            raise EditError(f'This roster has room for {table.capacity:,} jersey entries and the game has {len(rows):,}, so '
                            'nothing was changed.')
        had = table.count if tag == LIST else had
    if all(_rows(world.db, mine[tag]) == rows for tag, (_f, _s, rows) in new.items()):
        return 'This roster already has the same jerseys as the game.', [], []
    for tag, (_fields, _size, rows) in new.items():
        world._rewrite(tag, rows)
    now = len(new[LIST][2])
    if now == had:
        return 'The jerseys now match the game.', [f'Jersey list: {now:,} entries, some of them changed'], []
    what = f'{abs(now - had):,} more' if now > had else f'{abs(now - had):,} fewer'
    return (f'The jerseys now match the game: {what} jersey {"entry" if abs(now - had) == 1 else "entries"}.',
            [f'Jersey list: {had:,} -> {now:,} entries'], [])
