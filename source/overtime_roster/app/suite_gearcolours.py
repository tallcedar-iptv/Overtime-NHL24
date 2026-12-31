"""Changing the colours of gloves and helmet of one outfit of one team (the engine; no page of its own yet). The reading is
in suite_gearread.py.

The pictures of gloves and helmets are shared by all teams. The game colours them through their `_recolor` masks with the
zones of the table stockteamequipmenttable (hHbv) of nhl_game and initial_experience: one row per team, piece, make, look
and glove model, each column stored one higher, 0 for "any". Piece 5 is the skater gloves (zones 1 to 12 show on the
masks), piece 8 the helmet (zones 1 to 3). A row made for one make and look counts before an "any" row.

An outfit that only has shared rows gets a row of its own, so no other outfit changes: the row is put where the table is
sorted to and the rows are numbered again, as Hockey Modding Suite's JerseySlots.Write does (Sonku and its authors, see
nhl24_core/jerseys.py). Such a row carries one mark in the unused last bit, which is how utah_colours still finds the
game's own rows by their number. Writing, backup and undo are the Suite's (suite_legacy, suite_restore).
"""
import hashlib
import os
import re

from nhl24_core import codec, jerseys

from . import paths, suite_engine, suite_keep, suite_legacy, suite_restore, suite_t3db, utah_colours
from .suite_common import SuiteError
from .suite_gearread import LOOKS, MAKES, PARTS, PIECES, VARIANT, ZONES, _Gear, is_added, outfit_art, read_db
from .suite_gearread import TABLE  # noqa: F401 (utah_colours names the table through here)

KIND = 'gear-colours'
GAME_DBS = utah_colours.GAME_DBS

MSG_NO_ROW = 'The game has no {what} colours for this outfit, so nothing was changed.'
MSG_ASK = 'Pick colours for gloves or helmet, each as # and six digits.'
MSG_FULL = "The game's list of gear colours is full, so nothing was changed."
MSG_OLD = 'Something changed since this was looked at, so nothing was written. Look at it again.'
SAY_ONLY = 'Only this outfit changes. Gloves and helmets of the other outfits stay as they are.'
SAY_OWN = 'This outfit shared its colours with others, so it gets its own now.'
SAY_GOALIE = 'Goalie gear is not changed.'
SAY_ROSTER = 'A custom roster keeps its own colours, so put them into that roster too.'
SAY_FRANCHISE = 'A Franchise you already started may keep the old colours.'


# --- what was asked ---------------------------------------------------------------------------------------------------
def _asked(colours):
    """{piece: {part: number}} of what the caller gave; SuiteError when it is not that."""
    out = {}
    if not isinstance(colours, dict):
        raise SuiteError(MSG_ASK, 'colours')
    for what, parts in colours.items():
        if what not in PARTS or not isinstance(parts, dict):
            raise SuiteError(MSG_ASK, 'colours')
        for part, value in parts.items():
            if part not in PARTS[what] or not isinstance(value, str) or not re.fullmatch(r'#[0-9A-Fa-f]{6}', value):
                raise SuiteError(MSG_ASK, 'colours')
            out.setdefault(what, {})[part] = int(value[1:], 16)
    if not out:
        raise SuiteError(MSG_ASK, 'colours')
    return out


def plan_db(db, team, make, look, colours, *, art=None, seal=True):
    """(new bytes, changes, cells) of one database, in memory. changes: [{'what', 'done': 'changed' | 'added', 'model'}];
    cells: [[table, the game's own row number, field, value]] written into rows the game already had. `seal`: False for an open
    roster, which keeps the CRCs it was opened with until it is saved, after other edits too."""
    asked = _asked(colours)
    art = outfit_art(db, team, make, look) if art is None else art
    era, folder = MAKES.index(make), LOOKS.index(look)
    gear, changes, cells = _Gear(db), [], []
    table, rows = gear.table, gear.rows
    for what, parts in asked.items():
        piece = PIECES[what]
        places = gear.fits(team, piece, art, era, folder)
        if not places:
            raise SuiteError(MSG_NO_ROW.format(what=what[:-1] if what == 'gloves' else what), 'gear_row')
        values = {ZONES[zone - 1]: value for part, value in parts.items() for zone in PARTS[what][part]}
        for variant in sorted({0, *(rows.get(rows.rows[i], VARIANT) for i in places)}):
            places = gear.fits(team, piece, art, era, folder)
            at = gear.best(places, variant)
            if at is None:
                continue
            exact = [i for i in places if rows.get(rows.rows[i], VARIANT) == variant
                     and rows.get(rows.rows[i], jerseys.C_ERA) and rows.get(rows.rows[i], jerseys.C_FOLDER)]
            todo = [i for i in exact or [at] if any(rows.get(rows.rows[i], tag) != v for tag, v in values.items())]
            if not todo:
                continue
            if exact:
                for i in todo:
                    if not is_added(rows.rows[i], table.row_size):
                        stock = sum(not is_added(r, table.row_size) for r in rows.rows[:i])
                        cells += [[TABLE, stock, tag, v] for tag, v in values.items()]
                    rows.rows[i] = rows.put(rows.rows[i], **values)
            else:
                if len(rows.rows) >= table.capacity:
                    raise SuiteError(MSG_FULL, 'full')
                new = rows.put(rows.rows[at], **values,
                               **{jerseys.C_ERA: era + 1, jerseys.C_FOLDER: folder + 1, VARIANT: variant})
                jerseys._put_gear(rows, team, [new | gear.mark])
            changes.append({'what': what, 'done': 'changed' if exact else 'added', 'model': variant})
    if not changes:
        return bytes(db), [], []
    buf = bytearray(db)
    raw = b''.join(rows.out())
    buf[table.rows:table.rows + len(raw)] = raw
    suite_t3db._set_in_use(buf, table, len(rows.rows))
    return (suite_t3db.save_db(buf, bytes(db))[0] if seal else bytes(buf)), changes, cells


# --- the game ---------------------------------------------------------------------------------------------------------
def _read_dbs(game, oodle=None):
    return {name: suite_t3db.read_game_db(game['root'], game['index'], name, oodle=oodle) for name in GAME_DBS}


def read(game, team, make, look, *, oodle=None):
    """read_db of the installed game. `game`: {'root', 'index'} (SuiteCtl.jersey_game will do)."""
    return read_db(suite_t3db.read_game_db(game['root'], game['index'], 'nhl_game', oodle=oodle), team, make, look)


def _planned(dbs, team, make, look, colours, art=None):
    """{database: (new bytes, changes, cells)}. initial_experience is left out when it has no row for this."""
    art = outfit_art(dbs['nhl_game'], team, make, look) if art is None else art
    out = {}
    for name, raw in dbs.items():
        try:
            out[name] = plan_db(raw, team, make, look, colours, art=art)
        except SuiteError as err:
            if name == 'nhl_game' or err.code != 'gear_row':
                raise
    return out


def plan(game, team, make, look, colours, *, art=None, oodle=None):
    """What apply() will do; nothing is written. `team`: the core's team number; `make`, `look`: 'adidas', 'home';
    `colours`: {'gloves': {'main', 'second', 'trim', 'lettering'}, 'helmet': {'shell', 'second', 'lettering'}}, any of
    them, as '#RRGGBB'. `art`: the art number of an outfit the game does not list on this team (a new jersey in the open
    roster). SuiteError says why it cannot be done."""
    dbs = _read_dbs(game, oodle)
    art = outfit_art(dbs['nhl_game'], team, make, look) if art is None else art
    done = _planned(dbs, team, make, look, colours, art)
    changes = done['nhl_game'][1]
    try:
        name = jerseys.teams(dbs['nhl_game'])[team][0]
    except Exception:  # noqa: BLE001  (a name for the list only)
        name = f'Team {team}'
    says = [SAY_ONLY, *([SAY_OWN] if any(c['done'] == 'added' for c in changes) else []), SAY_GOALIE, SAY_ROSTER,
            SAY_FRANCHISE]
    return {'team': team, 'team_name': name, 'make': make, 'look': look, 'colours': colours, 'changes': changes,
            'art': art, 'now': read_db(dbs['nhl_game'], team, make, look, art=art), 'says': says,
            'files': {db: hashlib.sha256(raw).hexdigest() for db, raw in dbs.items()}}


def apply(game, planned, *, oodle=None, backups_dir=None, build_roots=None, progress=None, cancelled=None):
    """Writes a plan() in one Suite transaction, with its backup. Returns its result ('dir' is what undo() takes), or
    {'changed': 0} when the game has these colours already. SuiteError: nothing was changed."""
    problem = suite_engine.game_problem(game['root'], build_roots=build_roots)
    if problem:
        raise SuiteError(problem, 'process')
    dbs = _read_dbs(game, oodle)
    if {db: hashlib.sha256(raw).hexdigest() for db, raw in dbs.items()} != planned['files']:
        raise SuiteError(MSG_OLD, 'plan')
    done = _planned(dbs, planned['team'], planned['make'], planned['look'], planned['colours'], planned['art'])
    files = {suite_t3db.legacy_db_name(db): new for db, (new, changes, _c) in done.items() if changes}
    if not files:
        return {'changed': 0, 'noop': True}
    label = f"Gloves and helmet: {planned['team_name']}, {planned['make']} {planned['look']}"
    recipe = {'kind': KIND, 'what': label, 'cells': {db: cells for db, (_n, _ch, cells) in done.items() if cells}}
    return suite_legacy.replace_legacy(
        game['root'], game['index'], files, backups_dir=backups_dir or paths.app_path(paths.BACKUPS, 'suite'), oodle=oodle,
        progress=progress, cancelled=cancelled, kind=KIND, note=label, mod=recipe, build_roots=build_roots,
        known_index=lambda _root: (game['index'], game.get('key')), follow=True)


def undo(root, ident, *, build_roots=None, progress=None, cancelled=None, known_index=None, follow=False):
    """Takes one apply() back, by its result's 'dir', with Restore's rules: a newer change of the same files stays and is
    named instead."""
    return suite_restore.restore(root, name=os.path.basename(str(ident)), build_roots=build_roots, progress=progress,
                                 cancelled=cancelled, known_index=known_index, follow=follow)


def own_cells(root):
    """{database: {(table, the game's own row number, field): value}} the player set in rows the game already had."""
    out = {}
    try:
        for entry, recipe in suite_keep.in_place(suite_keep.live(root)['entries']):
            if entry.get('kind') == KIND:
                for db, cells in ((recipe or {}).get('cells') or {}).items():
                    out.setdefault(db, {}).update({tuple(c[:3]): c[3] for c in cells})
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        return {}
    return out


# --- the open roster --------------------------------------------------------------------------------------------------
def apply_to_roster(roster, planned):
    """The same rows into the open roster, as one undoable edit that the player's Save keeps (as the jersey lists are)."""
    seen = {}

    def work(world):
        raw, trailer = utah_colours._split_db(bytes(world.db))
        new, changes, _cells = plan_db(raw, planned['team'], planned['make'], planned['look'], planned['colours'],
                                       art=planned.get('art'), seal=not codec.bad_crcs(raw))
        seen.update(gear=changes)
        if not changes:
            return 'This roster has these glove and helmet colours already.', [], []
        utah = getattr(world, 'utah_display', False)
        world.db[:] = new + trailer
        world.__init__(world.db)
        world.utah_display = utah
        return 'Glove and helmet colours put into this roster.', ['Gear colours of one outfit changed'], []

    return {**roster._edit(KIND, work), **seen}
